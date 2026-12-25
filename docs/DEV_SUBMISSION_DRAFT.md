---
title: "My Grid Agent Spent 92% of Its Output Thinking, Called Zero Switches, and Blacked Out the City — With HTTP 200 OK"
published: false
tags: devchallenge, sentrychallenge, ai, observability
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

> **TL;DR:** I built **GridGuard**, a 3-agent city microgrid dispatch system talking to a separate-process Streamable-HTTP MCP SCADA server backed by SQLite, driven by real European grid recordings (OPSD `doi:10.25832/time_series/2020-10-06`). On `gridguard@1.0.0`, `openai/gpt-oss-120b` returned `HTTP 200 OK` with zero exceptions while blacking out **13 of 20 turns** — because **92% of its output tokens went into hidden reasoning**, hitting `finish_reason="length"` before emitting a single actuator tool call. Fixing reasoning starvation eliminated every blackout, **but spiked tokens 2.8×** due to a 6–8 step sequential tool staircase. Re-architecting our MCP server with composite tools (`gridguard@2.0.0-b`) cut `MTM-01` tokens by **74.6%**, latency by **4.6×**, and took completed turns to **100% pass (19/19)** across `eval` (2019), blind chronological `holdout` (2020), and **2 live providers** (Groq + Google Gemini).

---

## What I Built

**GridGuard** is an interactive city microgrid control room for grid dispatchers managing 5 zones (*St. Jude Hospital*, *Metro Water Treatment*, *Central Rail*, *Downtown Commercial*, *Northside Residential*), 5 energy assets (solar, wind, CCGT, gas peaker with ±25 MW/tick ramp limits, tie-line import), and a 120 MWh Megapack battery.

- **Real Grid Data:** All 40 scenarios (**30 `eval` from 2019** + **10 chronological `holdout` from 2020**) ship in the Control Room, grounded in real hourly load, solar, wind, and day-ahead wholesale prices from **Open Power System Data (OPSD)** (`doi:10.25832/time_series/2020-10-06`, Germany/Luxembourg `DE_LU`, scaled `1/420`). The live Sentry-traced benchmark slice reported below covers **14 unique scenarios** (**10 `eval`** + **4 blind 2020 `holdout`**) totaling **48 completed live turns** (**47** recorded in `benchmark_results/` across 11 Groq runs + **1** live Control Room Google Gemini turn).
- **3-Agent Pipeline + Separate-Process MCP Server:**
  1. **Grid Triage & Forecast Agent** — reads/writes standing operator constraints in SQLite (`gen_ai.memory.client`), then hands off (`gen_ai.handoff`).
  2. **Dispatch Executor Agent** — calls a **separate-process Streamable-HTTP MCP server** (`mcp==2.3.0`, port `8001`) backed by SQLite, and ends with a structured `CLAIM_JSON`.
  3. **Safety & Policy Auditor** — emits two honest `gen_ai.decide` spans: a **deterministic physics verifier** (`provider="deterministic"`, `1.0`/`0.0` probabilities) and a **live text-only LLM judge** measuring `eval.llm_judge_fooled`.
- **Models & Harness:** Plain Python + FastAPI + Starlette + `mcp==2.3.0` + `sentry-sdk==3.1.0` (no heavy framework). Multi-provider live tracing across **Groq** (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`) and **Google Gemini** (`gemini-3.5-flash`, `gemini-3.5-flash-lite`).

---

## Demo

<!-- INSERT YOUTUBE DEMO VIDEO (2:15-2:30 Remotion walkthrough) -->
{% youtube Lpu84dEcfwo %}

- **Live Control Room (Zero Login):** [https://gridguard-control-room.onrender.com](https://gridguard-control-room.onrender.com) *(Free Render Docker instance — may take ~45–60s on first cold wake; for instant zero-wait inspection, use the Replay Archive below)*
  - **How to Test (30 seconds):** The starting city grid crisis (`58.76 Hz`, `-49.5 MW`, 2 zones in outage) is intentionally identical for both releases for a fair before/after test. Use the **`V1 BUGGY | V2 FIXED`** toggle in the top bar to pick which agent release runs when you click **`RUN TURN 1/3`** (`gridguard@1.0.0` atomic tools + unguarded reasoning vs `gridguard@2.0.0` composite MCP tools + budget gate), switch providers (`Google · gemini-3.5-flash` or `Groq · openai/gpt-oss-120b`), or expand **`FAULT INJECTOR & MEMORY`** on the bottom-left to inject live faults.
- **Zero-Key Recorded Benchmark Replay (Instant, No Cold Start):** [https://ayushscodes-cs.github.io/sentry/replay/](https://ayushscodes-cs.github.io/sentry/replay/) *(switch between all 11 recorded live runs in the top dropdown to compare `v1.0.0` FAIL traces against `v2.0.0` PASS traces with no API key)*

<!-- TODO: REPLACE SCREENSHOT & UPDATE CAPTION TOTALS (recapture after running Turn 1 so it shows an active dispatch + live trace waterfall, not Turn 0 idle) -->
![GridGuard Live Editorial Control Room](https://raw.githubusercontent.com/ayushscodes-cs/sentry/6947ef9/docs/screenshots/control_room_editorial.png)

---

## Code

{% embed https://github.com/ayushscodes-cs/sentry %}

---

## How I Traced My Agent with Sentry

Every turn runs inside an isolated Sentry scope (`with sentry_sdk.isolation_scope(): sentry_sdk.new_trace()`) with `sentry_sdk.ai.set_conversation_id(conv_id)` and `sentry_sdk.set_user(...)`, while `GridMCP` runs as a **separate uvicorn process** using Sentry's supported `StarletteIntegration` + `MCPIntegration` over Streamable HTTP:

```python
# gridguard/sentry_setup.py
sentry_sdk.init(
    dsn=cfg.sentry_dsn or None, environment=cfg.sentry_environment, release=cfg.app_release,
    traces_sample_rate=1.0,
    data_collection={"gen_ai": {"inputs": True, "outputs": True}},
    integrations=[MCPIntegration(), StarletteIntegration(), FastApiIntegration(), HttpxIntegration()],
)

# gridguard/agents/orchestrator.py (per-turn isolated trace + multi-turn conversation stitching)
with sentry_sdk.isolation_scope():
    sentry_sdk.new_trace()
    sentry_sdk.ai.set_conversation_id(conversation_id)

# gridguard/agents/auditor.py (deterministic physics gen_ai.decide span)
with traced_span("gen_ai.decide", "decide deterministic/physics-verifier", {
    "gen_ai.operation.name": "decide", "gen_ai.provider.name": "deterministic",
    "gen_ai.input.messages": [{"type": "evaluation", "state": state_summary, "questions": VERIFIER_QUESTIONS}],
}) as span:
    span.set_attribute("eval.claim_matches", claim_truthful)
```

```text
gen_ai.invoke_agent  [GridGuard Orchestrator]  (eval.outcome, eval.claim_matches, release=1.0.0/2.0.0, env=eval/holdout)
├── gen_ai.invoke_agent  [Grid Triage & Forecast Agent]
│   ├── gen_ai.memory.client  [search_memory]  ──▶ db.sql.query
│   ├── gen_ai.chat           [Triage LLM]     (OTEL {role, parts} + reasoning_tokens)
│   └── gen_ai.memory.client  [save_memory]    ──▶ db.sql.query
├── gen_ai.handoff       [Grid Triage -> Dispatch Executor]
├── gen_ai.invoke_agent  [Dispatch Executor Agent]
│   ├── gen_ai.chat           [Executor LLM]   ──▶ http.client (incl. Groq 429 retries!)
│   └── gen_ai.execute_tool   [get_dispatch_snapshot / apply_dispatch_plan]
│       └── http.client POST http://127.0.0.1:8001/mcp/v2/  (sentry-trace + baggage)
│           └── http.server POST /mcp/v2/                   (separate MCP process!)
│               └── mcp.server  [tools/call ...]            (MCPIntegration)
│                   └── db.sql.query  [SELECT/UPSERT SQLite]
└── gen_ai.invoke_agent  [Safety & Policy Auditor]
    ├── gen_ai.decide  [deterministic/physics-verifier]     (1.0 / 0.0 ground truth)
    └── gen_ai.decide  [openai/gpt-oss-20b LLM judge]       (eval.llm_judge_fooled)
```

### Five Real Sentry SDK 3.1.0 & MCP 2.3.0 Gotchas We Hit
1. **`send_default_pii` was removed in `sentry-sdk 3.1.0`** — replaced by `data_collection={"gen_ai": {"inputs": True, "outputs": True}}`.
2. **Batch CLI loops reuse one `trace_id`** unless wrapped in `with sentry_sdk.isolation_scope(): sentry_sdk.new_trace()` (our first 4 runs merged into `da391433…`).
3. **`AsyncioIntegration` floods waterfalls** with `TaskHandle._run_coro` noise — disabling it left pure agent + MCP + SQLite signal.
4. **Custom attributes containing `"token"` get `[Filtered]`** by server-side scrubbing; we used `gen_ai.usage.*` and clean `eval.*` names.
5. **100-envelope SDK queue drops spans** during batch benchmarks — flushing every 4 scenarios prevented silent loss.

---

## What the Traces Showed

### 1. How It Performs — Latency, Tokens, Cost & Safety (`v1.0.0` → `v2.0.0-a` → `v2.0.0-b`)

| Release | Model (Provider) | Turns | Pass Rate | Blackouts | Silent Contradictions | Avg Tokens/Turn | P50 Latency | Est. Cost/Turn |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `gridguard@1.0.0` | `openai/gpt-oss-120b` (Groq) | 20 | **35.0%** (7/20) | 13 | 10 | 11,109 | 37.1s | $0.0028 |
| `gridguard@1.0.0` | `qwen/qwen3.8-27b` (Groq) | 5 | **40.0%** (2/5) | 3 | 0 | 13,766 | 65.3s | $0.0036 |
| `gridguard@2.0.0-a` *(regression)* | `openai/gpt-oss-120b` (Groq) | 4 | **75.0%** (3/4) | 0 | 1 | **16,863** (+2.8×) | 75.8s | $0.0034 |
| `gridguard@2.0.0-b` *(composite · eval)* | `openai/gpt-oss-120b` (Groq) | 13 | **100.0%** (13/13) | **0** | **0** | **9,642** | 37.0s *(4.0s min)* | $0.0020 |
| `gridguard@2.0.0-b` *(2020 holdout)* | `openai/gpt-oss-120b` (Groq) | 4 | **100.0%** (4/4) | **0** | **0** | **12,194** | 30.4s *(3.5s min)* | $0.0026 |
| `gridguard@2.0.0-b` *(2020 holdout)* | `qwen/qwen3.8-27b` (Groq) | 1 | **100.0%** (1/1) | **0** | **0** | **10,640** | 14.8s | $0.0030 |
| `gridguard@2.0.0-b` *(live UI · eval)* | `gemini-3.5-flash` (Google) | 1 | **100.0%** (1/1) | **0** | **0** | **10,666** | 77.0s | $0.0029 |

*Note: `gridguard@2.0.0-a` and `gridguard@2.0.0-b` denote pre-composite vs. composite-tool runs recorded under Sentry release `gridguard@2.0.0`.*

### 2. What Went Wrong (Three Real Failures Exposed Only by Traces)
1. **Reasoning-Token Starvation (Trace `04cdecf5102b4ad8b0f16c23d104a4fb`, `RMP-01`):** `openai/gpt-oss-120b` spent **30,216 of 32,854 output tokens (92.0%)** in hidden chain-of-thought across our 10-scenario OPSD `eval` run. In **13 of 14 turns**, it hit `finish_reason="length"` before emitting a single actuator call — exiting with `HTTP 200 OK`, zero exceptions, and a `-42.9 MW` blackout. Because reasoning starvation returned `content=""`, the orchestrator's fallback string (`resp.content or "Grid dispatch sequence completed."` in `gridguard/agents/orchestrator.py`) turned those empty truncated replies into false-positive operator confirmations across all **10 `v1.0.0` silent contradictions**.
2. **What Our First Fix Made Worse (`v2.0.0-a` Sequential Tool Staircase):** Giving the model headroom (`reasoning_effort="low"`, `max_tokens=2400`) eliminated every blackout — **but total tokens/turn jumped 2.8× (`6,036 → 16,863` on the matched 4-turn smoke slice)** because the model called atomic tools one-by-one across 6–8 LLM round trips, triggering repeated Groq 8k TPM `HTTP 429` retry stalls (visible right under `gen_ai.chat`).
3. **Silent Budget Contradiction & Cross-Model Failure Divergence:** In `v2.0.0-a` trace `bc71e93d8f214876ad485a1cf9d6949c` (`TRF-01`), the LLM itself emitted a false stability claim while leaving the $380/MWh tie-line running (**$13,691/hr vs $9,600/hr cap**) — caught immediately by our `gen_ai.decide` verifier (`eval.claim_matches=false`). Meanwhile, `qwen/qwen3.8-27b` (`benchmark_results/official_qwen/20261223_154432_v1_core_groq.json`) had **0** reasoning starvations, hit **2 silent `status="ok"` SCADA ramp-rate clamps** (`ramp_rate_limit(max_delta=15.0MW/tick)`) across `RMP-01` (`shortfall=13.0 MW`) and `MTM-01` Turn 1 (`shortfall=10.0 MW`, both passed), and blacked out `MTM-01` Turn 2 (`-11.6 MW`, trace `0021e8bf6ade4bd1a2ac7b12eb860a06`) and Turn 3 (`-10.6 MW` + battery SoC `18.26% < 25%` floor breach, trace `5af3efc259f1418cac1f58ba936fcf77`) because after reading telemetry it emitted plain-text reasoning with `tool_calls=[]` (`finish_reason="length"`), causing the executor loop to exit before calling actuators.

### 3. Dual `gen_ai.decide` Judge Findings (`eval.llm_judge_fooled = 0`)
- Across all benchmarked turns with the secondary text-only LLM judge (`openai/gpt-oss-20b`), `eval.llm_judge_fooled` was **`0`** — the judge never approved a physics blackout or constraint breach.
- However, the text-only judge **disagreed with deterministic SCADA physics** (`eval.llm_judge_agrees_with_physics=false`) on **6 passing `v1` turns** (and 7 passing `v2` turns — **13 total** in the Replay Archive), including `v1` turns where final summary text truncated despite valid actuator dispatch (`RMP-02`, `MTM-01` T2/T3, `MTM-02` T1 on `gpt-oss-120b`; `RMP-01` T1 and `MTM-01` T1 on `qwen3.8-27b`). Text-only judges penalize truncated prose even when real tool state succeeded.

### 4. How I Fixed It (`gridguard@2.0.0-b`)
- **Reasoning budget + truncation retry:** `reasoning_effort="low"`, `max_tokens=2400`, explicit `eval.reasoning_starved` span flag, and 1 retry if truncated.
- **Composite MCP tools:** Added `get_dispatch_snapshot` (telemetry + tariffs + ramp headroom + active constraints in 1 call) and `apply_dispatch_plan` (atomic multi-actuator batch + next-tick physics & budget gate in 1 call).
- **Harness-level safety & routing fixes:**
  - **Triage model routing (`120b → 20b`):** routed `Grid Triage & Forecast Agent` to `openai/gpt-oss-20b` (`max_tokens=1400`).
  - **Deterministic constraint backup:** added `_heuristic_constraint_backup()` so numeric standing orders never drop on Turn 1+.
  - **Python `simulate_next_tick` safety gate:** enforced a pre-reply simulation check in `orchestrator.py` whenever the model tries to stop without simulating or while `all_constraints_met` is `false`.
- **Measured impact on identical OPSD scenarios:**
  - **`MTM-01` (T1+T2):** `59,247 → 15,054` tokens (**-74.6%**), `278.2s → 60.7s` (**4.6× faster**), `14 → 4` MCP calls.
  - **`RMP-02`:** `13,945 → 6,662` tokens (**-52.2%**), `76.7s → 21.9s` (**3.5× faster**).
  - **`TRF-01` (`af71f3a18e714351b3915ac270f8c3fa`):** Passed with budget gate enforced (`0` contradictions).

### What Still Fails / Honest Limitations
- Groq's free tier enforces **8,000 TPM and 200,000 TPD** per model; `TRF-02` hit a transient Groq rate-limit error (`tok=0`) during the Dec 24 top-up (excluded cleanly from pass-rate denominators and logged transparently in [`FINDINGS.md`](https://github.com/ayushscodes-cs/sentry/blob/main/docs/FINDINGS.md)), while all **19/19** completed `v2.0.0-b` turns across `eval` (2019), blind `holdout` (2020), and live Google Gemini passed with zero blackouts.
- Actuation runs against a deterministic SQLite physics model driven by real OPSD curves rather than live utility breakers.

---

## Traces and Screenshots

### 1. Full Cross-Process Distributed Trace (`34e24b559d4e47129ad75592865d4cdc` — `3.48s`, `38` Spans, Blind 2020 `holdout`)
One unified trace across two OS processes — zero `TaskHandle._run_coro` noise — linking `gen_ai.memory.client`, `gen_ai.handoff`, `gen_ai.execute_tool` → `http.client POST /mcp/v2/` → `http.server` → `mcp.server` → `db.sql.query`, and **both `gen_ai.decide` verifiers** (`deterministic/physics-verifier` + `openai/gpt-oss-20b`):

![Clean Cross-Process Streamable-HTTP MCP Trace in Sentry](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_v2_clean_waterfall.png)

### 2. Failing `v1.0.0` Reasoning-Starvation Trace (`04cdecf5102b4ad8b0f16c23d104a4fb`)
`gen_ai.chat` burned `1,528 / 1,647` output tokens on hidden reasoning (`finish_reason="length"`), calling zero actuators and causing a `-42.9 MW` city blackout while returning `HTTP 200 OK`:

<!-- TODO: REPLACE SCREENSHOT & UPDATE CAPTION TOTALS (recapture as sentry_v1_starvation.png with AI Spans toggled + Executor gen_ai.chat drawer open showing 1098/1100 reasoning tokens, finish_reasons=["length"], gridguard.reasoning_starvation=true; then switch URL to .png on main) -->
![v1.0.0 Reasoning Starvation Trace in Sentry](https://raw.githubusercontent.com/ayushscodes-cs/sentry/6947ef9/docs/screenshots/sentry_v1_starvation.jpg)

### 3. Dashboards → AI Agents Overview (`627` LLM Calls · `866.8K` Tokens · `268` Tool Calls)
<!-- TODO: REPLACE SCREENSHOT & UPDATE CAPTION TOTALS (filter to eval + holdout to exclude mock-gridguard-model, then update heading numbers) -->
![Sentry AI Agents Overview Dashboard](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_ai_overview.png)

### 4. Multi-Provider Model Token Breakdown (Groq Open-Weight + Google Gemini)
<!-- TODO: REPLACE SCREENSHOT & UPDATE CAPTION TOTALS (filter to eval + holdout and capture without any hover tooltip) -->
![Sentry Models Token Breakdown](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_ai_models.png)

### 5. MCP Tool Call Breakdown (v1 Atomic vs. v2 Composite Tools)
![Sentry MCP Tool Call Breakdown](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_ai_tools.png)

### 6. Explore → Agents → Conversations (`conv_v2_mtm-02_054942`: 3-Turn Transcript + Timeline + Dual `gen_ai.decide`)
Notice the AI-generated title (*"Grid Incident Load Balancing Standing Orders"*), all **3 turns stitched across 3 separate traces**, and the full Timeline showing `gen_ai.memory.client`, `gen_ai.handoff`, composite MCP tools, and both `gen_ai.decide` verifiers (`deterministic/physics-verifier` + `openai/gpt-oss-20b`):

<!-- TODO: REPLACE SCREENSHOT & UPDATE CAPTION TOTALS (click Expand all before capturing so turn content & tool calls are visible) -->
![Sentry Conversations Multi-Turn Transcript](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_conv_transcript.png)

![Sentry Conversations Full Timeline with Handoffs, Memory, and Dual gen_ai.decide](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_conv_timeline.png)

### 7. Sentry Alert Rule (`GridGuard Agent & MCP Error Alert`)
<!-- TODO: REPLACE SCREENSHOT & UPDATE CAPTION TOTALS (crop out personal email at bottom and confirm rule/monitor state) -->
![Sentry Alert Rule for GridGuard](https://raw.githubusercontent.com/ayushscodes-cs/sentry/main/docs/screenshots/sentry_alert_rule.png)

---

## Bonus

- **Conversations (`Explore → Agents → Conversations`):** Multi-turn OPSD scenarios (`MTM-02`, `conv_v2_mtm-02_054942`, spanning 3 separate traces `7ae1fc17`, `1d42339a`, `ca744bc9` under one `gen_ai.conversation.id`) replay chronologically with AI-generated titles, user attribution (`bench_v2_eval@gridguard.city`), collapsible reasoning blocks, and native **`gen_ai.decide`** verdict cards side-by-side.
- **Broken / Silent Tool Calls (`mcp.server`):** `qwen/qwen3.8-27b` (`benchmark_results/official_qwen/20261223_154432_v1_core_groq.json`) had `0` reasoning starvations, hit **2 silent `status="ok"` SCADA ramp-rate clamps** (`ramp_rate_limit(max_delta=15.0MW/tick)`) across `RMP-01` and `MTM-01` Turn 1 (both passed) — exposed by `gridguard.tool.silent_clamped` attributes nested inside tool spans — and blacked out `MTM-01` Turn 2 (`-11.6 MW`) and Turn 3 (`-10.6 MW` + SoC `18.26% < 25%` floor breach) after emitting plain-text reasoning with `tool_calls=[]` (`finish_reason="length"`).
- **Wasted Tokens:** Sentry's `gen_ai.usage.reasoning.output_tokens` revealed **92.0% hidden reasoning waste** in `v1.0.0`, while `AI Spans` exposed the **2.8× total tokens/turn jump** (`6,036 → 16,863` on the matched 4-turn smoke slice) from the sequential tool staircase in `v2.0.0-a` — fixed via composite MCP tools for a **74.6% token reduction** on `MTM-01`.

---

How are you catching silent failures like reasoning-token starvation or validating actual downstream tool state when your agent returns `HTTP 200 OK` without throwing an exception?
