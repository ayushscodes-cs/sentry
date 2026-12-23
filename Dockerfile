FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    MCP_SERVER_URL=http://127.0.0.1:8001/mcp

COPY pyproject.toml README.md ./
COPY gridguard ./gridguard
COPY frontend ./frontend
COPY docs/replay ./docs/replay
COPY data/opsd_real_grid_profiles.json ./data/opsd_real_grid_profiles.json
COPY scripts/start_services.sh ./scripts/start_services.sh

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir "sentry-sdk>=3.0.0" mcp fastapi "uvicorn[standard]" openai pydantic httpx python-dotenv && \
    sed -i 's/\r$//' ./scripts/start_services.sh && \
    chmod +x ./scripts/start_services.sh && \
    mkdir -p /app/data && chmod -R 777 /app/data

EXPOSE 7860

CMD ["./scripts/start_services.sh"]
