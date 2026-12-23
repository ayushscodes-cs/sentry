"""Verify real MCP 2.3.0 JSON-RPC client-server calls + Sentry MCPIntegration middleware."""

from __future__ import annotations

import json
from pathlib import Path
import anyio
import pytest
from mcp.client.session import ClientSession
from mcp.shared.memory import create_client_server_memory_streams

from gridguard.engine.store import GridStore
from gridguard.sentry_setup import init_sentry
from gridguard.mcp_server.server import create_grid_mcp_server


def test_real_mcp_server_tools_and_sentry_middleware(tmp_path: Path):
    init_sentry()
    store = GridStore(tmp_path / "mcp_test.db")
    store.init_session("sess_mcp_01")
    mcp_server = create_grid_mcp_server(store, profile="v1")

    # Confirm Sentry MCPIntegration patched the lowlevel Server middleware!
    lowlevel = mcp_server._lowlevel_server
    mw_names = [getattr(m, "__name__", str(m)) for m in lowlevel.middleware]
    assert any("sentry" in n.lower() for n in mw_names), f"Sentry MCP middleware missing: {mw_names}"

    async def _run():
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
                async with ClientSession(client_read, client_write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    tool_names = [t.name for t in tools.tools]
                    assert "get_grid_telemetry" in tool_names
                    assert "set_generator_output" in tool_names
                    assert "dispatch_battery" in tool_names

                    tel_res = await session.call_tool(
                        "get_grid_telemetry",
                        {"session_id": "sess_mcp_01", "zone_id": "all"},
                    )
                    payload = json.loads(tel_res.content[0].text)
                    assert payload["total_demand_mw"] == 130.0
                    assert len(payload["recent_scada_samples"]) == 10  # 2 intervals * 5 zones!

                    gen_res = await session.call_tool(
                        "set_generator_output",
                        {"session_id": "sess_mcp_01", "unit_id": "gas_peaker", "target_mw": 70.0},
                    )
                    gen_data = json.loads(gen_res.content[0].text)
                    assert gen_data["status"] == "ok"
                    assert gen_data["clamped"] is True
                    assert gen_data["applied_mw"] == 38.0
                tg.cancel_scope.cancel()

    anyio.run(_run)
