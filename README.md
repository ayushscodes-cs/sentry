# GridGuard — Multi-Agent City Microgrid Control Room with Sentry Agent Tracing

![GridGuard Editorial Cover](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/gridguard_cover.png)

> Built for the **DEV × Sentry Agent Tracing Challenge** (`#sentrychallenge` / `#devchallenge`).

**GridGuard** is an interactive city microgrid control room controlled by a **3-agent AI dispatch team** talking to a **separate-process Streamable-HTTP MCP server** (`mcp==2.3.0`) backed by **SQLite**, grounded in real hourly European grid telemetry from **Open Power System Data (OPSD)** (`doi:10.25832/time_series/2020-10-06`), and instrumented end-to-end with **Sentry Python SDK 3.1.0 Agent Tracing**.

- **Live Control Room (Zero Login):** [https://gridguard-control-room.onrender.com](https://gridguard-control-room.onrender.com) *(toggle **`V1 BUGGY | V2 FIXED`** and click **`RUN TURN`**)*
- **Zero-Key Recorded Benchmark Replay (11 Live Runs):** [https://ayushscodes-cs.github.io/sentry/replay/](https://ayushscodes-cs.github.io/sentry/replay/)
- **2:17 Narrated Demo Video:** [https://youtu.be/dpuA7E6ICuk](https://youtu.be/dpuA7E6ICuk)
- **Empirical Findings & Trace Registry:** [`docs/FINDINGS.md`](https://github.com/ayushscodes-cs/sentry/blob/main/docs/FINDINGS.md)
- **DEV.to Submission Post:** [`docs/DEV_SUBMISSION_DRAFT.md`](https://github.com/ayushscodes-cs/sentry/blob/main/docs/DEV_SUBMISSION_DRAFT.md)

---

## Verified Benchmark Results (48 Live Sentry-Traced Turns · 2 Providers)

| Release | Model (Provider) | Turns | Pass Rate | Blackouts | Silent Contradictions | Avg Tokens/Turn | P50 Latency |
|---|---|---:|---:|---:|---:|---:|---:|
| **`gridguard@1.0.0`** *(Baseline)* | `openai/gpt-oss-120b` (Groq) | 20 | **35.0%** (7/20) | 13 | 10 | 11,109 | 34.9s |
| **`gridguard@1.0.0`** *(Baseline)* | `qwen/qwen3.8-27b` (Groq) | 5 | **40.0%** (2/5) | 3 | 0 | 13,766 | 65.3s |
| **`gridguard@2.0.0-a`** *(Honest Regression)* | `openai/gpt-oss-120b` (Groq) | 4 | **75.0%** (3/4) | 0 | 1 | **16,863** (+2.8×) | 75.8s |
| **`gridguard@2.0.0-b`** *(Composite · `eval`)* | `openai/gpt-oss-120b` (Groq) | 13 | **100.0%** (13/13) | **0** | **0** | **9,644** | 37.0s *(4.0s min)* |
| **`gridguard@2.0.0-b`** *(Blind 2020 `holdout`)* | `openai/gpt-oss-120b` (Groq) | 4 | **100.0%** (4/4) | **0** | **0** | **12,194** | 17.4s *(3.5s min)* |
| **`gridguard@2.0.0-b`** *(Blind 2020 `holdout`)* | `qwen/qwen3.8-27b` (Groq) | 1 | **100.0%** (1/1) | **0** | **0** | **10,640** | 14.8s |
| **`gridguard@2.0.0-b`** *(Live Control Room)* | `gemini-3.5-flash` (Google) | 1 | **100.0%** (1/1) | **0** | **0** | **10,666** | 77.0s |

- **Combined `gridguard@2.0.0-b`:** **19 / 19 valid turns PASSED (100.0%)**, **0 blackouts**, **0 silent contradictions**, **0 reasoning starvations**, **-74.9% tokens** and **4.6× faster** on `MTM-01`.
- *P50 Latency reports the standard interpolated median (`statistics.median`) across completed turns in each cohort (individual benchmark JSON `summary.p50_latency_ms` fields use upper-middle rank `sorted[n//2]`).*

---

## Visual Evidence & Sentry Agent Tracing Surfaces

| Clean 3.48s Cross-Process MCP Waterfall (`holdout`) | Multi-Turn Conversations Timeline + Dual `gen_ai.decide` |
|---|---|
| ![Cross-Process Waterfall](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_v2_clean_waterfall.png) | ![Conversations Timeline](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_conv_timeline.png) |

| Sentry AI Agents Overview (`393` LLM Calls · `594,092` Tokens) | Live Editorial Control Room |
|---|---|
| ![AI Agents Overview](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_ai_overview.png) | ![Live Control Room](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/control_room_editorial.png) |

---

## Full-Spectrum Sentry 3.1.0 Distributed Architecture

```text
Process A: FastAPI Control Room (:7860)
└── gen_ai.invoke_agent  [GridGuard Orchestrator]    (gen_ai.conversation.id + set_user + eval.*)
    ├── gen_ai.invoke_agent  [Grid Triage & Forecast Agent]
    │   ├── gen_ai.memory.client  [search_memory]    ──▶ db.sql.query (SQLite)
    │   ├── gen_ai.chat           [Triage LLM call]  ──▶ http.client (Groq / Google)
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

---

## Quickstart (Local Development)

### 1. Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -e .
```

### 2. Configure `.env`
Copy `.env.example` to `.env` and add your Sentry DSN plus `GROQ_API_KEY` and/or `GEMINI_API_KEY`:
```powershell
Copy-Item .env.example .env
```

### 3. Start Both Processes (Cross-Process Distributed Tracing)
**Terminal 1 — Streamable-HTTP MCP Server (`:8001`):**
```powershell
.\.venv\Scripts\uvicorn.exe gridguard.mcp_server.http_app:app --port 8001
```

**Terminal 2 — FastAPI Control Room (`:8000`):**
```powershell
$env:MCP_SERVER_URL='http://127.0.0.1:8001/mcp'
.\.venv\Scripts\uvicorn.exe gridguard.api.app:app --reload --port 8000
```

### 4. Run Automated Tests (Offline Deterministic Mode)
```powershell
$env:OFFLINE_MOCK_LLM='true'; .\.venv\Scripts\pytest.exe -v
```
