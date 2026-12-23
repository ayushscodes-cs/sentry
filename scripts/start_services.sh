#!/bin/sh
set -e

# 1. Start standalone GridMCP Streamable-HTTP server (port 8001)
uvicorn gridguard.mcp_server.http_app:app --host 127.0.0.1 --port 8001 &
MCP_PID=$!

# Give MCP service a moment to bind
sleep 2

# 2. Start GridGuard Control Room & Agent Gateway pointing to separate-process MCP
export MCP_SERVER_URL="http://127.0.0.1:8001/mcp"
exec uvicorn gridguard.api.app:app --host 0.0.0.0 --port "${PORT:-7860}"
