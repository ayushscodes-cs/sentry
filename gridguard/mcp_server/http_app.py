"""Standalone Streamable-HTTP MCP Server process for true cross-process Sentry distributed tracing.

Run as its own service:
    uvicorn gridguard.mcp_server.http_app:app --host 127.0.0.1 --port 8001

Sentry's official StarletteIntegration + MCPIntegration automatically continues the incoming
`sentry-trace` + `baggage` HTTP headers from the GridGuard Agent service, nesting:
    gridguard-agent (gen_ai.execute_tool -> http.client)
      └── gridguard-mcp-server (http.server POST /mcp -> mcp.server tools/call -> db.sql.query)
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.routing import Mount

from gridguard.config import get_settings
from gridguard.engine.store import GridStore
from gridguard.mcp_server.server import create_grid_mcp_server
from gridguard.sentry_setup import init_sentry

settings = get_settings()
init_sentry(settings)

store = GridStore(settings.resolved_db_path)

# Mount BOTH /mcp/v1 and /mcp/v2 so the agent can switch profiles without restarting the MCP service!
mcp_v1 = create_grid_mcp_server(store=store, profile="v1")
mcp_v2 = create_grid_mcp_server(store=store, profile="v2")

v1_app = mcp_v1.streamable_http_app(streamable_http_path="/", json_response=True, stateless_http=True)
v2_app = mcp_v2.streamable_http_app(streamable_http_path="/", json_response=True, stateless_http=True)


@asynccontextmanager
async def lifespan(_app: Starlette):
    async with mcp_v1.session_manager.run():
        async with mcp_v2.session_manager.run():
            yield


app = Starlette(
    routes=[
        Mount("/mcp/v1", app=v1_app),
        Mount("/mcp/v2", app=v2_app),
    ],
    lifespan=lifespan,
)
