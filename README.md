# GridGuard — Multi-Agent City Microgrid Control Room with Sentry Agent Tracing

> Built for the **Sentry Agent Tracing Challenge** (`#sentrychallenge` / `#devchallenge`).

**GridGuard** is an interactive visual city microgrid simulator controlled by a **3-agent AI dispatch team** talking to a **separate-process Streamable-HTTP MCP server** (`mcp==2.3.0`) backed by **SQLite**, grounded in real hourly grid telemetry from **Open Power System Data (OPSD)** (`doi:10.25832/time_series/2020-10-06`), and instrumented end-to-end with **Sentry Python SDK 3.1.0 Agent Tracing**.

- **Live Control Room (Zero Login):** [https://gridguard-control-room.onrender.com](https://gridguard-control-room.onrender.com)
- **Zero-Key Recorded Benchmark Replay:** [https://ayushscodes-cs.github.io/sentry/replay/](https://ayushscodes-cs.github.io/sentry/replay/)
- **Empirical Findings & Trace Registry:** [`docs/FINDINGS.md`](docs/FINDINGS.md)
- **DEV.to Submission Draft:** [`docs/DEV_SUBMISSION_DRAFT.md`](docs/DEV_SUBMISSION_DRAFT.md)

![GridGuard Live Editorial Control Room](docs/screenshots/control_room_editorial.png)

---

## Full-Spectrum Sentry 2026 Observability Architecture

Every operator turn emits a single unified **cross-process distributed trace** linking the FastAPI Control Room, 3 AI agents, memory, handoffs, separate-process Streamable-HTTP MCP server, SQLite SCADA historian, and dual `gen_ai.decide` verifiers:

```text
Process A: FastAPI Control Room (:7860)
└── gen_ai.invoke_agent  [GridGuard Orchestrator]    (gen_ai.conversation.id + set_user + eval.*)
    ├── gen_ai.invoke_agent  [Grid Triage & Forecast Agent]
    │   ├── gen_ai.memory.client  [search_memory]    ──▶ db.sql.query (SQLite)
    │   ├── gen_ai.chat           [Triage LLM call]  ──▶ http.client (Groq / Google / OpenRouter)
    │   └── gen_ai.memory.client  [save_memory]      ──▶ db.sql.query (SQLite)
    ├── gen_ai.handoff       [Triage -> Dispatch Executor]
    ├── gen_ai.invoke_agent  [Dispatch Executor Agent]
    │   ├── gen_ai.chat           [Executor LLM call]
    │   ├── gen_ai.execute_tool   [v1 atomic / v2 composite MCP tool]
    │   │   └── http.client POST /mcp/v2/  (sentry-trace + baggage propagated)
    │   │       └── Process B: Starlette Streamable-HTTP MCP Server (:8001)
    │   │           └── http.server POST /mcp/v2/
    │   │               └── mcp.server tools/call    (MCPIntegration)
    │   │                   └── db.sql.query         (SQLite SCADA state)
    │   └── gen_ai.chat           [Final dispatch reply + structured AgentDispatchClaim]
    └── gen_ai.invoke_agent  [Safety & Policy Auditor]
        ├── gen_ai.decide         [deterministic/physics-verifier (1.0 / 0.0)]
        └── gen_ai.decide         [live LLM-as-judge (measures eval.llm_judge_fooled)]
```

### Real Bugs Diagnosed via Sentry Traces (`v1.0.0` → `v2.0.0-a` → `v2.0.0-b`)
1. **Hidden Reasoning-Token Starvation (`v1.0.0`):** `openai/gpt-oss-120b` spent **92.0%** of its output tokens (`30,216 / 32,854`) on hidden reasoning, returning empty replies and causing blackouts across **13/20** baseline turns (`35.0%` pass rate).
2. **Silent SCADA Clamp & Multi-Turn Constraint Drop (`v1.0.0`):** `qwen/qwen3.8-27b` hit ramp-rate clamps (`2` clamped calls) and forgot Turn 1's battery floor constraint by Turn 3 (`40.0%` pass rate).
3. **Unbatched Tool Staircase Regression (`v2.0.0-a`):** Fixing reasoning starvation without composite MCP tools solved blackouts (`0`) but **increased tokens +2.8×** (`16,863 tok/turn`) and still suffered a silent tariff budget contradiction (`TRF-01`).
4. **Composite MCP + Budget Gate (`v2.0.0-b`):** Replacing sequential atomic tools with `get_dispatch_snapshot` + `apply_dispatch_plan` achieved **100% pass rate** (`6/6` on `gpt-oss-120b` `eval` + `1/1` on `qwen/qwen3.8-27b` 2020 `holdout`), cutting `MTM-01` tokens by **-74.6%** and latency by **4.6×**.

See [`docs/FINDINGS.md`](docs/FINDINGS.md) for the complete verified tables, Trace IDs, Conversation IDs, and 5 SDK/MCP gotchas.

---

## Quickstart (Local Development)

### 1. Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -e .
```

### 2. Configure `.env`
Copy `.env.example` to `.env` and add your Sentry DSN and at least one LLM provider key (`GROQ_API_KEY`, `GEMINI_API_KEY`, or `OPENROUTER_API_KEY`):

```powershell
Copy-Item .env.example .env
```

```env
SENTRY_DSN=https://...@o....ingest.us.sentry.io/...
SENTRY_ORG_SLUG=your-org-slug
SENTRY_PROJECT_SLUG=sentry-tracings

ACTIVE_PROVIDER=groq
GROQ_API_KEY=gsk_...
GROQ_PRIMARY_MODEL=openai/gpt-oss-120b
GROQ_SECONDARY_MODEL=openai/gpt-oss-20b

MCP_SERVER_URL=http://127.0.0.1:8001/mcp
```

### 3. Start Both Processes (Separate-Process Distributed Tracing)
**Terminal 1 — Streamable-HTTP MCP Server (`:8001`):**
```powershell
.\.venv\Scripts\uvicorn.exe gridguard.mcp_server.http_app:app --port 8001
```

**Terminal 2 — FastAPI Control Room (`:8000`):**
```powershell
.\.venv\Scripts\uvicorn.exe gridguard.api.app:app --reload --port 8000
```
- Interactive Control Room: **http://127.0.0.1:8000**
- Zero-Key Recorded Benchmark Replay: **http://127.0.0.1:8000/replay/**

### 4. Run Real OPSD Benchmarks (`eval` 2019 & `holdout` 2020)
```powershell
# Baseline v1.0.0 across 10 real 2019 OPSD scenarios
.\.venv\Scripts\python.exe -m gridguard.benchmark.runner --profile v1 --suite core --limit 10 --delay 15

# Fixed v2.0.0 across the same scenarios
.\.venv\Scripts\python.exe -m gridguard.benchmark.runner --profile v2 --suite core --limit 10 --delay 15

# Chronological 2020 holdout verification
.\.venv\Scripts\python.exe -m gridguard.benchmark.runner --profile v2 --suite holdout --limit 5 --delay 15

# Aggregate metrics and regenerate the static Replay site
.\.venv\Scripts\python.exe scripts/summarize_benchmarks.py
.\.venv\Scripts\python.exe scripts/export_replay_site.py
```

### 5. Run Automated Tests (Offline Deterministic Mode)
```powershell
$env:OFFLINE_MOCK_LLM='true'; .\.venv\Scripts\pytest.exe -v
```

### 6. Docker / Hugging Face Spaces Deployment
Both processes (MCP on `:8001` + FastAPI on `:7860`) run cleanly in a single container via `Dockerfile` and `scripts/start_services.sh`:
```bash
docker build -t gridguard .
docker run -p 7860:7860 --env-file .env gridguard
```
