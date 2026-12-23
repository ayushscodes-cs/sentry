---
title: "My Grid Agent Spent 92% of Its Output Thinking, Called Zero Switches, and Blacked Out the City — With HTTP 200 OK"
published: false
tags: devchallenge, sentrychallenge, ai, observability
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

> **TL;DR:** I built **GridGuard**, a 3-agent city microgrid dispatch system talking to a separate-process MCP SCADA server backed by SQLite, driven by real European grid recordings (OPSD `doi:10.25832/time_series/2020-10-06`). On `gridguard@1.0.0`, `openai/gpt-oss-120b` returned `HTTP 200 OK` with zero exceptions while blacking out **13 of 20 turns** — because **92% of its output tokens went into hidden reasoning**, hitting `finish_reason="length"` before emitting a single actuator tool call. Fixing reasoning starvation eliminated every blackout, **but spiked tokens 2.8×** due to a 6–8 step sequential tool staircase. Re-architecting our MCP server with composite tools (`gridguard@2.0.0`) cut `MTM-01` tokens by **74.6%**, latency by **4.6×**, and took completed turns to **100% pass (7/7)** across `eval` (2019) and chronological `holdout` (2020).

---

## What I Built

**GridGuard** is an interactive city microgrid control room for grid dispatchers managing 5 zones (*St. Jude Hospital*, *Metro Water Treatment*, *Central Rail*, *Downtown Commercial*, *Northside Residential*), 5 energy assets (solar, wind, CCGT, gas peaker with ±25 MW/tick ramp limits, tie-line import), and a 120 MWh Megapack battery.

- **Real Grid Data:** All 40 scenarios (**30 `eval` from 2019** + **10 chronological `holdout` from 2020**) are grounded in real hourly load, solar, wind, and day-ahead wholesale prices from **Open Power System Data (OPSD)** (`doi:10.25832/time_series/2020-10-06`, Germany/Luxembourg `DE_LU`, scaled `1/420`).
- **3-Agent Pipeline + Separate-Process MCP Server:**
  1. **Grid Triage & Forecast Agent** — reads/writes standing operator constraints in SQLite (`gen_ai.memory.client`), then hands off (`gen_ai.handoff`).
  2. **Dispatch Executor Agent** — calls a **separate-process Streamable-HTTP MCP server** (`mcp==2.3.0`, port `8001`) backed by SQLite, and ends with a structured `CLAIM_JSON`.
  3. **Safety & Policy Auditor** — emits two honest `gen_ai.decide` spans: a **deterministic physics verifier** (`provider="deterministic"`, `1.0`/`0.0` probabilities) and a **live text-only LLM judge** measuring `eval.llm_judge_fooled`.
- **Models & Harness:** Plain Python + FastAPI + Starlette + `mcp==2.3.0` + `sentry-sdk==3.1.0` (no heavy framework). Open-weight models on Groq free tier: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, and `qwen/qwen3.8-27b`.

---

## Demo

<!-- INSERT YOUTUBE DEMO VIDEO (2:15-2:30 Remotion walkthrough) -->
`{% youtube YOUR_VIDEO_ID %}`

- **Live Control Room (Zero Login):** `https://huggingface.co/spaces/YOUR_SPACE/gridguard` *(trigger a crisis, run live or switch to Recorded Replay, and click straight into the Sentry Trace)*
- **Zero-Key Recorded Benchmark Replay:** `https://YOUR_GITHUB_PAGES_URL/replay/` *(inspect every recorded run, structured claim, physics verdict, and span waterfall with no API key)*

<!-- INSERT 8-10s ANIMATED HERO GIF OF SVG CONTROL ROOM -->
![GridGuard Live SVG City Microgrid Control Room](docs/screenshots/hero_control_room.gif)

---

## Code

<!-- INSERT PUBLIC GITHUB REPO EMBED -->
`{% embed https://github.com/YOUR_USERNAME/gridguard-sentry %}`

---

## How I Traced My Agent with Sentry

Every turn runs inside an isolated Sentry scope (`with sentry_sdk.isolation_scope(): sentry_sdk.new_trace()`) with `sentry_sdk.ai.set_conversation_id(conv_id)` and `sentry_sdk.set_user(...)`, while `GridMCP` runs as a **separate uvicorn process** using Sentry's supported `StarletteIntegration` + `MCPIntegration` over Streamable HTTP:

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

### 1. How It Performs (`v1.0.0` vs. Unbatched `v2.0.0-a` vs. Composite MCP `v2.0.0-b`)

| Release | Model | Completed Turns | Pass Rate | Blackouts | Silent Contradictions | Reasoning Starvations | Avg Tokens/Turn |
|---|---|---:|---:|---:|---:|---:|---:|
| `gridguard@1.0.0` | `openai/gpt-oss-120b` | 20 | **35.0%** (7/20) | 13 | 10 | 15 | 11,109 |
| `gridguard@1.0.0` | `qwen/qwen3.8-27b` | 5 | **40.0%** (2/5) | 3 | 0 | 0 | 13,766 |
| `gridguard@2.0.0-a` *(regression)* | `openai/gpt-oss-120b` | 4 | **75.0%** (3/4) | 0 | 1 | 0 | **16,863** (+2.8×) |
| `gridguard@2.0.0-b` *(composite)* | `openai/gpt-oss-120b` | 6 | **100.0%** (6/6) | **0** | **0** | **0** | **8,617** |
| `gridguard@2.0.0-b` *(2020 holdout)* | `qwen/qwen3.8-27b` | 1 | **100.0%** (1/1) | **0** | **0** | **0** | **10,640** |

### 2. What Went Wrong (Three Real Failures Exposed Only by Traces)
1. **Reasoning-Token Starvation (Trace `04cdecf5102b4ad8b0f16c23d104a4fb`, `RMP-01`):** `openai/gpt-oss-120b` spent **30,216 of 32,854 output tokens (92.0%)** in hidden chain-of-thought across our 10-scenario OPSD `eval` run. In **13 of 14 turns**, it hit `finish_reason="length"` before emitting a single actuator call — exiting with `HTTP 200 OK`, zero exceptions, and a `-42.9 MW` blackout.
2. **What Our First Fix Made Worse (`v2.0.0-a` Sequential Tool Staircase):** Giving the model headroom (`reasoning_effort="low"`, `max_tokens=2400`) eliminated every blackout — **but input tokens jumped 2.8× to `16,863`/turn** because the model called atomic tools one-by-one across 6–8 LLM round trips, triggering repeated Groq 8k TPM `HTTP 429` retry stalls (visible right under `gen_ai.chat`).
3. **Silent Budget Contradiction & Ramp Clamps:** In trace `bc71e93d8f214876ad485a1cf9d6949c` (`TRF-01`), the agent balanced the grid at `0.0 MW` while leaving the \$380/MWh tie-line running (**\$13,691/hr vs \$9,600/hr cap**) and claimed success — caught immediately by our `gen_ai.decide` verifier (`eval.claim_matches=false`). Meanwhile `qwen/qwen3.8-27b` (`conv_v1_mtm-01_154432`) hit **2 silent SCADA ramp-rate clamps** and breached the battery SoC floor on Turn 3.

### 3. How I Fixed It (`gridguard@2.0.0-b`)
- **Reasoning budget + truncation retry:** `reasoning_effort="low"`, `max_tokens=2400`, explicit `eval.reasoning_starved` span flag, and 1 retry if truncated.
- **Composite MCP tools:** Added `get_dispatch_snapshot` (telemetry + tariffs + ramp headroom + active constraints in 1 call) and `apply_dispatch_plan` (atomic multi-actuator batch + next-tick physics & budget gate in 1 call).
- **Measured impact on identical OPSD scenarios:**
  - **`MTM-01` (T1+T2):** `59,247 → 15,054` tokens (**-74.6%**), `278.2s → 60.7s` (**4.6× faster**), `14 → 4` MCP calls.
  - **`RMP-02`:** `13,945 → 6,662` tokens (**-52.2%**), `76.7s → 21.9s` (**3.5× faster**).
  - **`TRF-01` (`af71f3a18e714351b3915ac270f8c3fa`):** Passed with budget gate enforced (`0` contradictions).

### What Still Fails / Honest Limitations
- Groq's free tier enforces **8,000 TPM and 200,000 TPD** per model; `v1.0.0` alone burned `186,209` tokens across 10 scenarios (`84,099` on `MTM-01` alone!), hitting the daily cap partway through `v2.0.0` (4/4 turns executed before the cap passed).
- Actuation runs against a deterministic SQLite physics model driven by real OPSD curves rather than live utility breakers.

---

## Traces and Screenshots

<!-- CAPTURE THESE 7 EXACT SENTRY SCREENSHOTS FROM https://ayush-h1.sentry.io -->
1. **Cross-Process Distributed Trace (`1ba3c633cc9b41958bd59678fccd21f1`):** `gen_ai.execute_tool` → `http.client POST /mcp/v2/` → `http.server` → `mcp.server` → `db.sql.query` *(already captured in Screenshot #1!)*
2. **Failing `v1.0.0` Reasoning Starvation Trace (`04cdecf5102b4ad8b0f16c23d104a4fb`):** `gen_ai.chat` showing `1,528` reasoning tokens, `finish_reason="length"`, 0 actuators *(already captured in Screenshot #2!)*
3. **Dashboards → AI Agents → Overview:** Comparing `gridguard@1.0.0` vs `gridguard@2.0.0` across `eval` and `holdout`.
4. **Dashboards → AI Agents → Models:** Comparing `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, and `qwen/qwen3.8-27b` token types (input, output, reasoning, cached) & cost.
5. **Dashboards → AI Agents → Tools:** Atomic v1 tools vs composite `get_dispatch_snapshot` + `apply_dispatch_plan`.
6. **Explore → Agents → Conversations (`conv_v2_mtm-01_153701` & `conv_v2_trf-01_071746`):** Multi-turn Transcript + Timeline + native **`gen_ai.decide`** evaluation cards!
7. **Sentry Alert Monitor:** Alert configured on `eval.claim_matches:false` / `eval.reasoning_starved:true`.

---

## Bonus

- **Conversations (`Explore → Agents → Conversations`):** Multi-turn OPSD scenarios (`MTM-01` spanning 3 separate traces under one `gen_ai.conversation.id`) replay chronologically with AI-generated titles, user attribution (`bench_v2_eval@gridguard.city`), collapsible reasoning blocks, and native **`gen_ai.decide`** verdict cards side-by-side.
- **Broken / Silent Tool Calls (`mcp.server`):** `qwen/qwen3.8-27b` (`conv_v1_mtm-01_154432`) hit **2 silent SCADA ramp-rate clamps** (`status: "ok"`, `clamped: true`) that caused Turn 2 & Turn 3 blackouts — exposed by `gridguard.scada.clamped` attributes nested inside `mcp.server` spans.
- **Wasted Tokens:** Sentry's `gen_ai.usage.reasoning.output_tokens` revealed **92.0% hidden reasoning waste** in `v1.0.0`, while `AI Spans` exposed the **2.8× sequential tool staircase** in `v2.0.0-a` — fixed via composite MCP tools for a **74.6% token reduction** on `MTM-01`.
