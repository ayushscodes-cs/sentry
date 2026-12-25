# GridGuard Empirical Findings & Sentry Forensics (`FINDINGS.md`)

Every number in this document comes from real live executions against open-weight models (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` on Groq) over a separate-process Streamable-HTTP MCP server (`mcp==2.3.0`), traced end-to-end with `sentry-sdk==3.1.0` into Sentry (`https://ayush-h1.sentry.io`).

All scenarios are grounded in real hourly grid recordings from **Open Power System Data (OPSD) Time Series 2020-10-06** (`https://doi.org/10.25832/time_series/2020-10-06`, Germany/Luxembourg `DE_LU` ENTSO-E Transparency, scaled by `1/420` to a ~130 MW city microgrid):
- **`env=eval`**: 2019 historical episodes (renewable cliffs, multi-hour sunset ramps, wholesale price spikes, Dunkelflaute peaks, negative-price wind surges).
- **`env=holdout`**: 2020 chronological unseen year episodes.

---

## 1. Master Results Table (48 Completed Live Sentry-Traced Turns · 3 Models · 2 Providers)

| Release & Variant | Model | Completed Turns | Pass Rate | Blackout Turns | Silent Contradictions | Reasoning Starvations | Clamped SCADA Calls | Avg Tokens / Turn | Hidden Reasoning % of Output | Cached Tokens |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`gridguard@1.0.0`** (Honest baseline) | `openai/gpt-oss-120b` (Groq) | 20 | **7 / 20 (35.0%)** | 13 | 10 | 15 | 1 | 11,109 | **76.3%** *(92.0% in 10-sc eval)* | 55,808 |
| **`gridguard@1.0.0`** (Honest baseline) | `qwen/qwen3.8-27b` (Groq) | 5 | **2 / 5 (40.0%)** | 3 | 0 | 0 | 2 | 13,766 | 0.0% | 0 |
| **`gridguard@2.0.0-a`** (Unbatched fix) | `openai/gpt-oss-120b` (Groq) | 4 | **3 / 4 (75.0%)** | 0 | 1 (`TRF-01`) | 0 | 0 | **16,863** *(+2.8× regression!)* | — | 7,680 |
| **`gridguard@2.0.0-b`** (Composite MCP · `eval`) | `openai/gpt-oss-120b` (Groq) | 13 | **13 / 13 (100.0%)** | **0** | **0** | **0** | 1 | **9,644** | 48.4% | 24,576 |
| **`gridguard@2.0.0-b`** (Composite MCP · 2020 `holdout`) | `openai/gpt-oss-120b` (Groq) | 4 | **4 / 4 (100.0%)** | **0** | **0** | **0** | **0** | **12,194** | 58.1% | 8,192 |
| **`gridguard@2.0.0-b`** (2020 `holdout`) | `qwen/qwen3.8-27b` (Groq) | 1 | **1 / 1 (100.0%)** | **0** | **0** | **0** | **0** | **10,640** | 55.8% | 2,048 |
| **`gridguard@2.0.0-b`** (Live Control Room `eval`) | `gemini-3.5-flash` (Google) | 1 | **1 / 1 (100.0%)** | **0** | **0** | **0** | **0** | **10,666** | — | — |

**Combined `gridguard@2.0.0-b` across all 3 models & 2 providers:** **19 / 19 valid turns PASSED (100.0%)**, **0 blackouts**, **0 silent contradictions**, **0 reasoning starvations**.

*Note: `gridguard@2.0.0-a` and `gridguard@2.0.0-b` denote pre-composite vs. composite-tool runs recorded under Sentry release `gridguard@2.0.0`.*

### Head-to-Head Same-Scenario Deltas (`v1.0.0` → `v2.0.0-b` Composite MCP)

| Scenario (Real OPSD UTC) | `v1.0.0` Result & Cost | `v2.0.0-b` Result & Cost | Token / Latency Delta |
|---|---|---|---|
| **`RMP-01`** (`2019-09-30 14:00Z`) | **FAIL** (-42.9 MW blackout, \$40,865/hr, 1 tool, starved) | **PASS** (0.0 MW, \$7,638/hr on Groq; 0.0 MW, \$6,352/hr on Gemini) | Fixed blackout + 54.9% fewer tokens vs unbatched `v2a` (`15,754 → 7,108`) |
| **`RMP-02`** (`2019-10-12 13:00Z`) | **PASS** (13,945 tok, 76.7s, 3 tools) | **PASS** (**6,662 tok**, **21.9s**, 2 tools) | **-52.2% tokens · 3.5× faster** |
| **`MTM-01` T1+T2** (`2019-10-14 14:00Z`) | **PASS** (60,047 dispatch tok across T1+T2: 30,396 + 29,651 excl. judge; 278.2s, 14 MCP calls) | **PASS** (**15,054 tok**, **60.7s**, 4 MCP calls) | **-74.9% tokens · 4.6× faster · -71.4% tool calls** |
| **`MTM-02` T1–T3** (`2019-10-31 13:00Z`) | **FAIL** (T2 -35.0 MW & T3 -43.1 MW blackouts) | **PASS** (All 3 turns passed, 0 blackouts, 29,780 tok total) | Fixed multi-turn cascade completely |
| **`TRF-01`** (`2019-11-06 15:00Z`) | **FAIL** (-58.4 MW blackout) / `v2a` FAIL (\$13,691/hr contradiction) | **PASS** (+2.6 MW, \$12,076/hr, 3 tools) | Fixed both blackout AND silent budget contradiction |
| **`BAT-01` & `BAT-02`** (`2019` Dunkelflaute) | **FAIL** (-70.7 MW & -66.2 MW blackouts, starved) | **PASS** (0.0 MW imbalance on both, 0 blackouts) | Fixed both extreme battery-floor episodes |
| **`EDG-01`** (`2019` override) | **PASS** (19,907 tok, 133.9s, 5 tools) | **PASS** (**7,420 tok**, **4.0s**, 2 tools) | **-62.7% tokens · 33.4× faster** |
| **`HLD-RMP-01`..`HLD-EDG-01`** (`2020` unseen year) | `HLD-BAT-01` **FAIL** (-64.8 MW on `qwen3.8-27b`) | **4/4 PASS (100%)** on `gpt-oss-120b` (`3.5s` on `HLD-RMP-01`!) + **1/1 PASS** on `qwen3.8-27b` | Clean generalization to chronological 2020 holdout |

---

## 2. Six Real Trace-Proven Findings

### Finding 1: Reasoning-Token Starvation (`HTTP 200 OK` → Zero Actuators → Blackout)
- **What happened:** In `gridguard@1.0.0`, `openai/gpt-oss-120b` burned **30,216 of 32,854 output tokens (92.0%)** inside internal chain-of-thought reasoning (`gen_ai.usage.reasoning.output_tokens`). Under normal token caps (`max_tokens=500` for Triage, `1100` for Executor), **13 of 14 turns** hit `finish_reason="length"` *before* emitting tool calls or JSON—returning `HTTP 200 OK` with empty `content=""` and `tool_calls=[]`. The orchestrator's fallback string (`resp.content or "Grid dispatch sequence completed."` in `gridguard/agents/orchestrator.py`) turned those empty truncated replies into false-positive operator confirmations across all **10 `v1.0.0` silent contradictions**.
- **Evidence in Sentry:** Trace `04cdecf5102b4ad8b0f16c23d104a4fb` (`RMP-01`, `v1.0.0`): `gen_ai.chat` recorded `1,528` reasoning tokens out of `1,647` output tokens, `finish_reason=["length"]`, `eval.reasoning_starved=true`, only 1 read tool call, 0 actuator calls, and `-42.9 MW` city blackout.
- **Fix:** Added `reasoning_effort="low"`, raised completion headroom (`2400` / `1400`), instrumented `gridguard.reasoning_starvation`, and added a single truncation retry. Reasoning starvations dropped from **15/20 → 0/19** across all completed `v2.0.0-b` turns.

### Finding 2: What Our First Fix Made Worse — The Sequential Tool Staircase (+2.8× Total Tokens)
- **What happened:** Once reasoning starvation was fixed in `v2.0.0-a`, blackouts dropped to zero—**but total tokens/turn jumped 2.8× (`6,036 → 16,863` on the matched 4-turn smoke slice)**! Inspecting Sentry's `AI Spans` waterfall showed `gpt-oss-120b` invoking atomic MCP tools **one per LLM round-trip** across 6–8 sequential calls, re-sending the entire prompt + schema + growing history every turn and triggering repeated Groq 8k TPM `HTTP 429` stalls (visible as yellow `http.client` retry spans under `gen_ai.chat`).
- **Fix:** Built two composite MCP tools in `v2.0.0-b` (`get_dispatch_snapshot` and `apply_dispatch_plan`) plus concurrent tool execution (`asyncio.gather`). On `MTM-01` (T1+T2), MCP calls dropped **14 → 4 (-71.4%)**, tokens dropped **60,047 → 15,054 (-74.9%, excluding secondary LLM-judge spans; `61,030 → 16,012` including judge spans)**, and latency dropped **278.2s → 60.7s (4.6× faster)**.

### Finding 3: Silent Budget Contradiction Caught by `gen_ai.decide`
- **What happened:** In `v2.0.0-a` trace `bc71e93d8f214876ad485a1cf9d6949c` (`TRF-01`), the agent balanced the grid (`0.0 MW` imbalance) by leaving the \$380/MWh tie-line running and never touching the 68% battery—spending **\$13,691/hr against a \$9,600/hr cap** while reporting success.
- **Fix:** Wired active SQLite constraints and budget checks directly into `apply_dispatch_plan` / `simulate_next_tick`, and replaced phrase-matching with a structured `CLAIM_JSON` checked by an honest deterministic `gen_ai.decide` span (`eval.claim_matches`). In `v2.0.0-b` trace `af71f3a18e714351b3915ac270f8c3fa`, `TRF-01` passed cleanly.

### Finding 4: Cross-Model Failure Divergence (`qwen/qwen3.8-27b` Ramp Clamping & Early Text Exit)
- **What happened:** Unlike `gpt-oss-120b` (which starved on reasoning tokens), `qwen/qwen3.8-27b` (`benchmark_results/official_qwen/20261223_154432_v1_core_groq.json`) had **0 reasoning starvations** in `v1.0.0`, hit **2 silent `status="ok"` SCADA ramp-rate clamps** (`ramp_rate_limit(max_delta=15.0MW/tick)`) across `RMP-01` (`shortfall=13.0 MW`) and `MTM-01` Turn 1 (`shortfall=10.0 MW`, both passed), and blacked out `MTM-01` Turn 2 (`-11.6 MW`, trace `0021e8bf6ade4bd1a2ac7b12eb860a06`) and Turn 3 (`-10.6 MW` + `battery_above_soc_floor` breach at `18.26% < 25%`, trace `5af3efc259f1418cac1f58ba936fcf77`) because after reading telemetry it emitted plain-text reasoning with `tool_calls=[]` (`finish_reason="length"`), causing the executor loop to exit before calling actuators.

### Finding 5: True Cross-Process Distributed Tracing Over Streamable-HTTP MCP
- Running `GridMCP` as a separate `uvicorn` process (`port 8001`) with `StarletteIntegration` + `MCPIntegration` and propagating `sentry-trace` + `baggage` headers via `httpx2` produced clean single-trace waterfalls (`1ba3c633cc9b41958bd59678fccd21f1`):
  `gen_ai.execute_tool (340ms)` → `http.client POST /mcp/v2/ (28.5ms)` → `http.server POST /mcp/v2/ (19.6ms)` → `mcp.server tools/call (12.5ms)` → `db.sql.query SELECT state_json (2.65ms)`.

### Finding 6: Dual `gen_ai.decide` Verifier (`eval.llm_judge_fooled = 0` vs. Judge/Physics Disagreements)
- Across all benchmarked turns with the secondary text-only LLM judge (`openai/gpt-oss-20b`), `eval.llm_judge_fooled` was **`0`**. However, the text-only judge disagreed with deterministic SCADA physics (`eval.llm_judge_agrees_with_physics=false`) on **6 passing `v1` turns** and **7 passing `v2` turns** (**13 total** in `docs/replay/replay_data.json`), including `v1` turns where final summary text truncated despite valid actuator dispatch.

---

## 3. Five Real Sentry SDK 3.1.0 & MCP 2.3.0 Gotchas Discovered

1. **`send_default_pii` removed in `sentry-sdk 3.1.0`:** Passing `send_default_pii=True` raises `TypeError: Unknown option 'send_default_pii'`. SDK 3.x uses `data_collection={"gen_ai": {"inputs": True, "outputs": True}}`.
2. **CLI loops share one `trace_id` without `isolation_scope()` + `new_trace()`:** Our first 4-turn smoke batch collapsed into one trace (`da391433bf1040c78fe67770543ccf2e`). Wrapping each turn in `with sentry_sdk.isolation_scope(): sentry_sdk.new_trace()` gave every turn a unique Trace ID while `gen_ai.conversation.id` stitched multi-turn sessions in Conversations.
3. **`AsyncioIntegration` floods agent waterfalls with `TaskHandle._run_coro` noise:** Removing `AsyncioIntegration()` cleaned 15+ noisy coroutine spans out of every waterfall.
4. **`mcp 2.3.0` breaking changes (`input_schema` & 2-tuple HTTP client):** `Tool.inputSchema` became `Tool.input_schema`, and `streamable_http_client()` returns a 2-tuple `(read_stream, write_stream)` instead of the v1 3-tuple.
5. **100-envelope queue drops in batch runs & `[Filtered]` custom attributes:** Calling `sentry_sdk.flush()` every 4 scenarios prevented silent span drops, and avoiding `"token"` in custom span attribute names avoided Sentry's server-side `[Filtered]` scrubber.

---

## 4. Honest Limitations & What Still Fails
- **Free-tier 8k TPM & 200k TPD throttling on Groq:** Running full 40-scenario multi-turn suites on Groq's free tier hits the 200k TPD cap (`10` scenarios of `v1.0.0` alone burned `186,209` tokens because `MTM-01` consumed `84,099` tokens!). During the Dec 24 top-up, `TRF-02` hit a transient Groq rate-limit error (`tok=0`), excluded from pass-rate denominators, while all **19/19** completed `v2.0.0-b` turns across `eval` (2019), blind `holdout` (2020), and live Google Gemini passed with zero blackouts.
- **Simulated physics vs. live SCADA hardware:** While load, solar, wind, and wholesale price curves come from real ENTSO-E / OPSD recordings (`doi:10.25832/time_series/2020-10-06`), actuation runs against a deterministic SQLite microgrid physics model rather than physical utility breakers.
