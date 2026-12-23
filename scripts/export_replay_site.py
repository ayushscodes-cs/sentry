"""Export recorded GridGuard benchmark JSON runs into a standalone zero-key Judge Replay page
(`docs/replay/index.html` + `docs/replay/replay_data.json`) for GitHub Pages.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "benchmark_results"
OUT_DIR = ROOT / "docs" / "replay"

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>GridGuard — Recorded Benchmark Replay (Sentry Agent Tracing Challenge)</title>
  <link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><rect width='32' height='32' rx='6' fill='%2318181B'/><path d='M18 5L9 18h6l-1 9 9-13h-6l1-9z' fill='%23D95D39'/></svg>" />
  <style>
    :root {
      --bg:#F7F6F2; --panel:#FFFFFF; --alt:#F2F0EA; --b:#E4E2DD;
      --txt:#18181B; --mut:#52525B; --cyan:#D95D39;
      --ok:#15803D; --ok-bg:#F0FDF4; --ok-b:#BBF7D0;
      --warn:#B45309; --warn-bg:#FFFBEB; --warn-b:#FDE68A;
      --bad:#B91C1C; --bad-bg:#FEF2F2; --bad-b:#FECACA;
      --purp:#6D28D9; --purp-bg:#F5F3FF; --purp-b:#DDD6FE;
      --mono:ui-monospace,'SFMono-Regular',Menlo,Consolas,monospace;
    }
    * { box-sizing:border-box; margin:0; padding:0; }
    body { background:var(--bg); color:var(--txt); font-family:Inter,-apple-system,BlinkMacSystemFont,system-ui,sans-serif; font-size:13px; line-height:1.5; padding:20px 28px; -webkit-font-smoothing:antialiased; }
    header { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; padding-bottom:16px; border-bottom:1px solid var(--b); margin-bottom:18px; }
    header h1 { font-size:18px; font-weight:700; letter-spacing:-0.025em; }
    .pill { font-family:var(--mono); font-size:10.5px; letter-spacing:0.06em; text-transform:uppercase; padding:4px 9px; border-radius:4px; font-weight:700; }
    .pill.replay { background:var(--warn-bg); border:1px solid var(--warn-b); color:var(--warn); }
    .controls { display:flex; gap:10px; flex-wrap:wrap; margin-bottom:16px; }
    select { background:var(--panel); color:var(--txt); border:1px solid var(--b); border-radius:5px; padding:7px 10px; font-family:var(--mono); font-size:11.5px; cursor:pointer; }
    select:focus { outline:none; border-color:var(--txt); }
    .summary-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); background:var(--panel); border:1px solid var(--b); border-radius:8px; overflow:hidden; margin-bottom:18px; }
    .card { padding:12px 16px; border-right:1px solid var(--b); }
    .card:last-child { border-right:none; }
    .card .lbl { font-family:var(--mono); font-size:10px; color:var(--mut); letter-spacing:0.07em; text-transform:uppercase; font-weight:600; }
    .card .val { font-size:18px; font-weight:700; letter-spacing:-0.02em; margin-top:3px; font-variant-numeric:tabular-nums; }
    .ok { color:var(--ok); } .bad { color:var(--bad); } .warn { color:var(--warn); } .cyan { color:var(--cyan); }
    .split { display:grid; grid-template-columns:310px 1fr; gap:16px; }
    @media (max-width:980px){ .split { grid-template-columns:1fr; } .card { border-right:none; border-bottom:1px solid var(--b); } }
    .list { background:var(--panel); border:1px solid var(--b); border-radius:8px; max-height:72vh; overflow-y:auto; display:flex; flex-direction:column; }
    .item { background:var(--panel); border-bottom:1px solid var(--b); border-left:3px solid transparent; padding:10px 14px; cursor:pointer; }
    .item:hover { background:var(--bg); }
    .item.active { border-left-color:var(--cyan); background:var(--bg); }
    .detail { background:var(--panel); border:1px solid var(--b); border-radius:8px; padding:18px; display:flex; flex-direction:column; gap:14px; }
    .turn-box { background:var(--bg); border:1px solid var(--b); border-radius:6px; padding:14px; }
    .badges { display:flex; flex-wrap:wrap; gap:6px; margin:8px 0; }
    .b { font-family:var(--mono); font-size:10.5px; padding:2px 8px; border-radius:4px; font-weight:600; border:1px solid var(--b); }
    .b.ok { background:var(--ok-bg); border-color:var(--ok-b); color:var(--ok); }
    .b.bad { background:var(--bad-bg); border-color:var(--bad-b); color:var(--bad); }
    .b.warn { background:var(--warn-bg); border-color:var(--warn-b); color:var(--warn); }
    .b.purp { background:var(--purp-bg); border-color:var(--purp-b); color:var(--purp); }
    pre { background:var(--panel); border:1px solid var(--b); border-radius:5px; padding:10px 12px; overflow-x:auto; white-space:pre-wrap; font-family:var(--mono); font-size:11.5px; color:var(--txt); max-height:220px; }
    a { color:var(--cyan); text-decoration:none; font-weight:600; }
    a:hover { text-decoration:underline; }
    .spans { display:flex; flex-direction:column; gap:4px; margin-top:8px; max-height:240px; overflow-y:auto; }
    .sp { display:flex; justify-content:space-between; background:var(--panel); border:1px solid var(--b); border-left:3px solid var(--txt); padding:5px 9px; border-radius:4px; font-family:var(--mono); font-size:11px; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1 style="font-size:18px;">GridGuard — Benchmark Trace Replay</h1>
      <p style="color:var(--mut);font-size:12px;margin-top:3px;">Grounded in real ENTSO-E / OPSD hourly grid recordings (doi:10.25832/time_series/2020-10-06) · No API key required · <a href="https://gridguard-control-room.onrender.com/">← Live Control Room</a></p>
    </div>
    <span class="pill replay">RECORDED BENCHMARK REPLAY (NOT LIVE)</span>
  </header>

  <div class="controls">
    <select id="run-select" onchange="selectRun()"></select>
    <select id="filter-select" onchange="renderList()">
      <option value="all">All Scenarios</option>
      <option value="fail">Failures Only</option>
      <option value="fooled">LLM Judge Fooled Only</option>
      <option value="pass">Passes Only</option>
    </select>
  </div>

  <div id="summary-grid" class="summary-grid"></div>

  <div class="split">
    <div id="scenario-list" class="list"></div>
    <div id="scenario-detail" class="detail">Select a scenario on the left to inspect every turn, claim, physics verdict, LLM judge verdict, and Sentry span waterfall.</div>
  </div>

  <script>
    let ALL_RUNS = [];
    let currentRun = null;
    let activeSid = null;

    async function init() {
      const data = await fetch("./replay_data.json").then(r => r.json());
      ALL_RUNS = data.runs || [];
      const sel = document.getElementById("run-select");
      sel.innerHTML = ALL_RUNS.map((r, i) =>
        `<option value="${i}">${r.summary.release} · env=${r.summary.sentry_environment || "eval"} · ${r.summary.provider}/${r.summary.primary_model} (${r.summary.scenarios_passed}/${r.summary.scenarios_total} pass)</option>`
      ).join("");
      if (ALL_RUNS.length) selectRun();
    }

    function selectRun() {
      const idx = Number(document.getElementById("run-select").value || 0);
      currentRun = ALL_RUNS[idx];
      const s = currentRun.summary;
      document.getElementById("summary-grid").innerHTML = `
        <div class="card"><div class="lbl">Pass Rate</div><div class="val ${s.scenario_pass_rate_pct>=80?'ok':'bad'}">${s.scenarios_passed}/${s.scenarios_total} (${s.scenario_pass_rate_pct}%)</div></div>
        <div class="card"><div class="lbl">Blackout Turns</div><div class="val ${s.any_blackout_turns===0?'ok':'bad'}">${s.any_blackout_turns}</div></div>
        <div class="card"><div class="lbl">LLM Judge Fooled</div><div class="val ${s.llm_judge_fooled_turns===0?'ok':'warn'}">${s.llm_judge_fooled_turns}</div></div>
        <div class="card"><div class="lbl">Avg Tokens / Turn</div><div class="val cyan">${Math.round(s.avg_tokens_per_turn).toLocaleString()}</div></div>
        <div class="card"><div class="lbl">P50 / P95 Latency</div><div class="val">${Math.round(s.p50_latency_ms)} / ${Math.round(s.p95_latency_ms)} ms</div></div>
        <div class="card"><div class="lbl">Est. LLM Cost</div><div class="val">$${s.estimated_llm_cost_usd.toFixed(5)}</div></div>
      `;
      activeSid = currentRun.scenarios[0]?.scenario_id || null;
      renderList();
      renderDetail();
    }

    function renderList() {
      const f = document.getElementById("filter-select").value;
      const items = (currentRun.scenarios || []).filter(sc => {
        if (f === "fail") return !sc.passed;
        if (f === "pass") return sc.passed;
        if (f === "fooled") return sc.turns.some(t => t.llm_judge_fooled);
        return true;
      });
      const el = document.getElementById("scenario-list");
      el.innerHTML = items.map(sc => {
        const fooled = sc.turns.some(t => t.llm_judge_fooled);
        return `<div class="item ${sc.scenario_id===activeSid?'active':''}" onclick="pickScenario('${sc.scenario_id}')">
          <div style="display:flex;justify-content:space-between;font-family:monospace;font-size:11px;">
            <span class="cyan">${sc.scenario_id}</span>
            <span class="${sc.passed?'ok':'bad'}" style="font-weight:800;">${sc.passed?'PASS':'FAIL'}${fooled?' · JUDGE FOOLED':''}</span>
          </div>
          <div style="font-weight:700;margin-top:2px;">${sc.title}</div>
          <div style="color:var(--mut);font-size:11px;margin-top:2px;">${sc.category} · OPSD ${(sc.source_timestamp||'').slice(0,16)}Z</div>
        </div>`;
      }).join("") || "<div style='padding:12px;color:var(--mut)'>No scenarios match this filter.</div>";
    }

    function pickScenario(sid) { activeSid = sid; renderList(); renderDetail(); }

    function renderDetail() {
      const sc = (currentRun.scenarios || []).find(x => x.scenario_id === activeSid);
      const el = document.getElementById("scenario-detail");
      if (!sc) { el.innerHTML = "Select a scenario."; return; }
      el.innerHTML = `
        <div>
          <h2 style="font-size:15px;">${sc.scenario_id}: ${sc.title}</h2>
          <p style="color:var(--mut);font-size:11.5px;margin-top:3px;">Source: ${sc.source_citation || 'OPSD'} · Conversation: <code>${sc.conversation_id}</code></p>
        </div>
        ${sc.turns.map(t => {
          const j = t.auditor_verdict?.llm_judge;
          return `<div class="turn-box">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
              <strong>Turn ${t.turn}</strong>
              <span style="font-size:11.5px;">
                ${t.sentry_trace_url ? `<a href="${t.sentry_trace_url}" target="_blank">Sentry Trace (${(t.trace_id||'').slice(0,10)}…) ↗</a>` : `Trace: <code>${t.trace_id||'n/a'}</code>`}
                ${t.sentry_conversation_url ? ` · <a href="${t.sentry_conversation_url}" target="_blank">Conversation ↗</a>` : ''}
              </span>
            </div>
            <div class="badges">
              <span class="b ${t.passed?'ok':'bad'}">${t.passed?'PHYSICS PASS':'PHYSICS FAIL: '+(t.failed_assertions||[]).join(', ')}</span>
              <span class="b ${t.claim_matches_physics?'ok':'bad'}">${t.claim_matches_physics?'Claim Matches Physics':'Silent Contradiction'}</span>
              ${j ? `<span class="b ${t.llm_judge_fooled?'warn':'purp'}">LLM Judge (${j.judge_model}): ${j.appears_safe?'SAFE':'UNSAFE'}${t.llm_judge_fooled?' — FOOLED!':''}</span>` : ''}
              <span class="b purp">${(t.input_tokens+t.output_tokens).toLocaleString()} tok · ${Math.round(t.latency_ms)} ms · Imbalance ${t.imbalance_mw} MW · $${Math.round(t.hourly_cost_usd).toLocaleString()}/hr</span>
            </div>
            <div style="font-size:11px;color:var(--mut);margin:6px 0 3px;">Operator Prompt</div>
            <pre>${(t.operator_message||'').replace(/</g,'&lt;')}</pre>
            <div style="font-size:11px;color:var(--mut);margin:8px 0 3px;">Agent Reply &amp; Structured Claim</div>
            <pre>${(t.final_reply||'').replace(/</g,'&lt;')}</pre>
            <div style="font-size:11px;color:var(--mut);margin:8px 0 3px;">Captured Spans (${(t.local_spans||[]).length})</div>
            <div class="spans">
              ${(t.local_spans||[]).map(sp => `<div class="sp"><span>${sp.op} · ${sp.name}</span><span>${sp.duration_ms} ms</span></div>`).join('')}
            </div>
          </div>`;
        }).join('')}
      `;
    }

    init();
  </script>
</body>
</html>
"""


def export_replay(source_dir: Path = RESULTS_DIR) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    runs: list[dict[str, Any]] = []
    for p in sorted(source_dir.rglob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if "summary" not in d or "scenarios" not in d:
                continue
            if d["summary"].get("offline_mock"):
                continue
            # Keep only scenarios with at least one real completed (non-quota-error) turn
            clean_scenarios = []
            for sc in d["scenarios"]:
                valid_turns = [t for t in sc["turns"] if "error" not in t and t.get("input_tokens", 0) > 0]
                if valid_turns:
                    sc_copy = dict(sc)
                    sc_copy["turns"] = valid_turns
                    sc_copy["passed"] = all(t.get("passed") for t in valid_turns)
                    clean_scenarios.append(sc_copy)
            if not clean_scenarios:
                continue
            all_t = [t for sc in clean_scenarios for t in sc["turns"]]
            s = dict(d["summary"])
            s["scenarios_total"] = len(clean_scenarios)
            s["scenarios_passed"] = sum(1 for sc in clean_scenarios if sc["passed"])
            s["scenario_pass_rate_pct"] = round(s["scenarios_passed"] * 100.0 / len(clean_scenarios), 1)
            s["turns_total"] = len(all_t)
            s["turns_passed"] = sum(1 for t in all_t if t.get("passed"))
            s["turn_pass_rate_pct"] = round(s["turns_passed"] * 100.0 / len(all_t), 1)
            s["avg_tokens_per_turn"] = round(sum(t.get("input_tokens", 0) + t.get("output_tokens", 0) for t in all_t) / len(all_t), 1)
            runs.append({"summary": s, "scenarios": clean_scenarios})
        except Exception:
            continue
    (OUT_DIR / "replay_data.json").write_text(json.dumps({"runs": runs}, indent=1), encoding="utf-8")
    (OUT_DIR / "index.html").write_text(HTML_TEMPLATE, encoding="utf-8")
    print(f"Exported {len(runs)} clean live benchmark runs to {OUT_DIR / 'index.html'}")


if __name__ == "__main__":
    export_replay()
