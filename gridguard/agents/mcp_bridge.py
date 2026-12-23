"""MCP Client <-> GridMCP Server bridge supporting BOTH:
  1. Separate-process Streamable HTTP (`MCP_SERVER_URL`, e.g. http://127.0.0.1:8001/mcp)
     with Sentry's supported `sentry-trace` + `baggage` HTTP header propagation!
  2. In-process JSON-RPC memory streams fallback (for fast unit tests when MCP_SERVER_URL is unset).
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import anyio
import httpx2
import sentry_sdk
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.memory import create_client_server_memory_streams

from gridguard.engine.store import GridStore
from gridguard.mcp_server.server import create_grid_mcp_server
from gridguard.sentry_setup import traced_span


class MCPBridge:
    """Executes real JSON-RPC MCP tool calls inside Sentry `gen_ai.execute_tool` spans."""

    def __init__(
        self,
        session: ClientSession,
        tool_schemas: list[dict[str, Any]],
        tool_descriptions: dict[str, str],
        transport_mode: str = "memory",
    ):
        self._session = session
        self.openai_tools = tool_schemas
        self._descriptions = tool_descriptions
        self.transport_mode = transport_mode
        self.tool_call_count = 0
        self.clamped_call_count = 0
        self.error_call_count = 0

    async def call_tool(
        self,
        *,
        agent_name: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> str:
        self.tool_call_count += 1
        desc = self._descriptions.get(tool_name, f"GridGuard MCP tool {tool_name}")

        with traced_span(
            "gen_ai.execute_tool",
            f"execute_tool {tool_name}",
            {
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.agent.name": agent_name,
                "gen_ai.pipeline.name": "gridguard-microgrid-dispatch",
                "gen_ai.tool.name": tool_name,
                "gen_ai.tool.description": desc,
                "gen_ai.tool.call.arguments": arguments,
                "gridguard.mcp.transport": self.transport_mode,
            },
        ) as span:
            try:
                res = await self._session.call_tool(tool_name, arguments)
                text_out = ""
                if res.content:
                    text_out = "\n".join(
                        getattr(block, "text", str(block)) for block in res.content
                    )
                span.set_attribute("gen_ai.tool.call.result", text_out)

                if getattr(res, "is_error", getattr(res, "isError", False)):
                    self.error_call_count += 1
                    span.set_error("MCPToolError", text_out[:240])
                else:
                    try:
                        parsed = json.loads(text_out)
                        if isinstance(parsed, dict):
                            if parsed.get("status") == "error":
                                self.error_call_count += 1
                                span.set_error(
                                    str(parsed.get("error_code", "ToolLogicalError")),
                                    str(parsed.get("message", "Tool returned status=error")),
                                )
                            elif parsed.get("clamped"):
                                self.clamped_call_count += 1
                                span.set_attribute("gridguard.tool.silent_clamped", True)
                                span.set_attribute("gridguard.tool.clamp_reason", str(parsed.get("clamp_reason", "")))
                                span.set_attribute("gridguard.tool.shortfall_mw", float(parsed.get("shortfall_mw", 0.0)))
                    except Exception:
                        pass

                return text_out
            except Exception as exc:
                self.error_call_count += 1
                span.set_error(type(exc).__name__, repr(exc))
                raise


def _build_openai_tool_schemas(listed_tools: Any, profile: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
    openai_tools: list[dict[str, Any]] = []
    descriptions: dict[str, str] = {}
    for t in listed_tools.tools:
        # In v2, expose the 2 composite tools + simulate_next_tick cleanly to minimize schema overhead!
        if profile == "v2" and t.name in ("get_grid_telemetry", "get_tariff_schedule"):
            continue
        descriptions[t.name] = t.description or ""
        raw_schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None)
        schema = dict(raw_schema) if raw_schema else {"type": "object", "properties": {}}
        props = dict(schema.get("properties", {}))
        props.pop("session_id", None)
        req = [r for r in schema.get("required", []) if r != "session_id"]
        clean_schema = {"type": "object", "properties": props, "required": req}
        openai_tools.append(
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description or "",
                    "parameters": clean_schema,
                },
            }
        )
    return openai_tools, descriptions


async def _inject_sentry_headers(request: httpx2.Request) -> None:
    """Propagate Sentry distributed trace headers across the HTTP boundary to the MCP service."""
    tp = sentry_sdk.get_traceparent()
    bg = sentry_sdk.get_baggage()
    if tp:
        request.headers["sentry-trace"] = tp
    if bg:
        request.headers["baggage"] = bg


@asynccontextmanager
async def open_mcp_bridge(
    store: GridStore,
    profile: str = "v1",
    mcp_base_url: str | None = None,
) -> AsyncIterator[MCPBridge]:
    """Connect to separate-process Streamable HTTP MCP server if configured, else in-process MCP."""
    base = (mcp_base_url or os.getenv("MCP_SERVER_URL", "")).strip().rstrip("/")
    if base:
        endpoint = f"{base}/{profile}/" if not base.endswith(f"/{profile}") else f"{base}/"
        async with httpx2.AsyncClient(
            timeout=30.0,
            event_hooks={"request": [_inject_sentry_headers]},
        ) as http_client:
            async with streamable_http_client(endpoint, http_client=http_client) as streams:
                read_s, write_s = streams[0], streams[1]
                async with ClientSession(read_s, write_s) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    openai_tools, descriptions = _build_openai_tool_schemas(listed, profile)
                    yield MCPBridge(
                        session=session,
                        tool_schemas=openai_tools,
                        tool_descriptions=descriptions,
                        transport_mode="streamable_http",
                    )
        return

    # In-process JSON-RPC fallback (unit tests & single-process mode)
    mcp_server = create_grid_mcp_server(store=store, profile=profile)
    lowlevel = mcp_server._lowlevel_server
    async with create_client_server_memory_streams() as (client_streams, server_streams):
        client_read, client_write = client_streams
        server_read, server_write = server_streams
        async with anyio.create_task_group() as tg:
            tg.start_soon(
                lowlevel.run,
                server_read,
                server_write,
                lowlevel.create_initialization_options(),
            )
            try:
                async with ClientSession(client_read, client_write) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    openai_tools, descriptions = _build_openai_tool_schemas(listed, profile)
                    yield MCPBridge(
                        session=session,
                        tool_schemas=openai_tools,
                        tool_descriptions=descriptions,
                        transport_mode="memory",
                    )
            finally:
                tg.cancel_scope.cancel()
