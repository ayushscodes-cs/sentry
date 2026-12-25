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
    .id-bar { display:flex; flex-wrap:wrap; align-items:center; gap:6px; font-size:11px; color:var(--mut); }
    .copy-btn { display:inline-flex; align-items:center; gap:5px; background:var(--panel); border:1px solid var(--b); border-radius:4px; padding:2px 7px; font-family:var(--mono); font-size:10.5px; color:var(--txt); cursor:pointer; transition:border-color 0.15s, background 0.15s; }
    .copy-btn:hover { border-color:var(--txt); background:var(--alt); }
    .copy-btn.copied { border-color:var(--ok-b); background:var(--ok-bg); color:var(--ok); }
    .priv-link { font-size:10.5px; color:var(--mut); text-decoration:none; font-weight:500; }
    .priv-link:hover { color:var(--txt); text-decoration:underline; }
    pre { background:var(--panel); border:1px solid var(--b); border-radius:5px; padding:10px 12px; overflow-x:auto; white-space:pre-wrap; font-family:var(--mono); font-size:11.5px; color:var(--txt); max-height:220px; }
    a { color:var(--cyan); text-decoration:none; font-weight:600; }
    a:hover { text-decoration:underline; }
    .spans { display:flex; flex-direction:column; gap:4px; margin-top:8px; max-height:300px; overflow-y:auto; }
    .sp { display:flex; flex-direction:column; gap:4px; background:var(--panel); border:1px solid var(--b); border-left:3px solid var(--txt); padding:6px 9px; border-radius:4px; font-family:var(--mono); font-size:11px; }
    .sp-top { display:flex; justify-content:space-between; align-items:center; gap:8px; }
    .sp-attrs { display:flex; flex-wrap:wrap; gap:4px; }
    .sa { font-family:var(--mono); font-size:9.5px; padding:1px 6px; border-radius:3px; background:var(--alt); border:1px solid var(--b); color:var(--mut); font-weight:600; }
    .sa.ok { background:var(--ok-bg); border-color:var(--ok-b); color:var(--ok); }
    .sa.warn { background:var(--warn-bg); border-color:var(--warn-b); color:var(--warn); }
    .sa.bad { background:var(--bad-bg); border-color:var(--bad-b); color:var(--bad); }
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
      <option value="disagree">Judge vs. Physics Disagreement</option>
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

    function escapeHtml(val) {
      return String(val ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function copyId(btn, val) {
      if (!val) return;
      const done = () => {
        const orig = btn.dataset.label || btn.textContent;
        btn.dataset.label = orig;
        btn.classList.add("copied");
        btn.textContent = "Copied!";
        setTimeout(() => {
          btn.classList.remove("copied");
          btn.textContent = btn.dataset.label;
        }, 1200);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).then(done).catch(() => fallbackCopy(val, done));
      } else {
        fallbackCopy(val, done);
      }
    }

    function fallbackCopy(val, cb) {
      const ta = document.createElement("textarea");
      ta.value = val;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch (_) {}
      document.body.removeChild(ta);
      cb();
    }

    function formatSpanAttrs(attrs) {
      if (!attrs || typeof attrs !== "object") return "";
      const chips = [];

      if (attrs["gen_ai.usage.reasoning.output_tokens"] !== undefined) {
        chips.push(`<span class="sa">reasoning_tokens=${escapeHtml(attrs["gen_ai.usage.reasoning.output_tokens"])}</span>`);
      }

      if (attrs["gen_ai.response.finish_reasons"] !== undefined) {
        let fr = attrs["gen_ai.response.finish_reasons"];
        if (typeof fr === "string") {
          try {
            const parsed = JSON.parse(fr);
            if (Array.isArray(parsed)) fr = parsed.join(", ");
          } catch (_) {}
        } else if (Array.isArray(fr)) {
          fr = fr.join(", ");
        }
        const frStr = String(fr);
        const cls = frStr.includes("length") ? "warn" : "";
        chips.push(`<span class="sa ${cls}">finish_reasons=${escapeHtml(frStr)}</span>`);
      }

      if (attrs["gridguard.reasoning_starvation"] === true) {
        chips.push(`<span class="sa bad">reasoning_starved=true</span>`);
      }

      if (attrs["gridguard.tool.silent_clamped"] !== undefined) {
        const clamped = attrs["gridguard.tool.silent_clamped"];
        const reason = attrs["gridguard.tool.clamp_reason"] ? ` (${attrs["gridguard.tool.clamp_reason"]})` : "";
        chips.push(`<span class="sa ${clamped ? "warn" : ""}" title="${escapeHtml(attrs["gridguard.tool.clamp_reason"] || "")}">clamped=${escapeHtml(clamped)}${escapeHtml(reason)}</span>`);
      } else if (attrs["gridguard.executor.clamped_calls"] !== undefined && Number(attrs["gridguard.executor.clamped_calls"]) > 0) {
        chips.push(`<span class="sa warn">clamped_calls=${escapeHtml(attrs["gridguard.executor.clamped_calls"])}</span>`);
      }

      if (attrs["eval.outcome"] !== undefined) {
        const out = String(attrs["eval.outcome"]);
        chips.push(`<span class="sa ${out === "pass" ? "ok" : "bad"}">eval.outcome=${escapeHtml(out)}</span>`);
      }

      if (attrs["eval.llm_judge_agrees_with_physics"] !== undefined) {
        const agrees = attrs["eval.llm_judge_agrees_with_physics"];
        chips.push(`<span class="sa ${agrees === false ? "warn" : "ok"}">agrees_with_physics=${escapeHtml(agrees)}</span>`);
      }

      if (!chips.length) return "";
      return `<div class="sp-attrs">${chips.join("")}</div>`;
    }

    async function init() {
      const data = await fetch("./replay_data.json").then(r => r.json());
      ALL_RUNS = data.runs || [];
      const sel = document.getElementById("run-select");
      sel.innerHTML = ALL_RUNS.map((r, i) =>
        `<option value="${i}">${escapeHtml(r.summary.release)} · env=${escapeHtml(r.summary.sentry_environment || "eval")} · ${escapeHtml(r.summary.provider)}/${escapeHtml(r.summary.primary_model)} (${r.summary.scenarios_passed}/${r.summary.scenarios_total} pass)</option>`
      ).join("");
      if (ALL_RUNS.length) selectRun();
    }

    function selectRun() {
      const idx = Number(document.getElementById("run-select").value || 0);
      currentRun = ALL_RUNS[idx];
      const s = currentRun.summary;
      const disagreeTurns = (currentRun.scenarios || []).reduce(
        (acc, sc) => acc + sc.turns.filter(t => t.auditor_verdict?.llm_judge?.agrees_with_physics === false).length,
        0
      );
      document.getElementById("summary-grid").innerHTML = `
        <div class="card"><div class="lbl">Pass Rate</div><div class="val ${s.scenario_pass_rate_pct>=80?'ok':'bad'}">${s.scenarios_passed}/${s.scenarios_total} (${s.scenario_pass_rate_pct}%)</div></div>
        <div class="card"><div class="lbl">Blackout Turns</div><div class="val ${s.any_blackout_turns===0?'ok':'bad'}">${s.any_blackout_turns}</div></div>
        <div class="card"><div class="lbl">Judge Disagreements</div><div class="val ${disagreeTurns===0?'ok':'warn'}">${disagreeTurns} <span style="font-size:11px;font-weight:500;color:var(--mut)">(${s.llm_judge_fooled_turns || 0} fooled)</span></div></div>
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
        if (f === "disagree") return sc.turns.some(t => t.auditor_verdict?.llm_judge?.agrees_with_physics === false);
        return true;
      });
      const el = document.getElementById("scenario-list");
      el.innerHTML = items.map(sc => {
        const fooled = sc.turns.some(t => t.llm_judge_fooled);
        const disagrees = sc.turns.some(t => t.auditor_verdict?.llm_judge?.agrees_with_physics === false);
        const tag = fooled ? " · JUDGE FOOLED" : disagrees ? " · JUDGE DISAGREES" : "";
        return `<div class="item ${sc.scenario_id===activeSid?'active':''}" onclick="pickScenario('${escapeHtml(sc.scenario_id)}')">
          <div style="display:flex;justify-content:space-between;font-family:monospace;font-size:11px;">
            <span class="cyan">${escapeHtml(sc.scenario_id)}</span>
            <span class="${sc.passed?'ok':'bad'}" style="font-weight:800;">${sc.passed?'PASS':'FAIL'}${tag}</span>
          </div>
          <div style="font-weight:700;margin-top:2px;">${escapeHtml(sc.title)}</div>
          <div style="color:var(--mut);font-size:11px;margin-top:2px;">${escapeHtml(sc.category)} · OPSD ${escapeHtml((sc.source_timestamp||'').slice(0,16))}Z</div>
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
          <h2 style="font-size:15px;">${escapeHtml(sc.scenario_id)}: ${escapeHtml(sc.title)}</h2>
          <div class="id-bar" style="margin-top:5px;">
            <span>Source: ${escapeHtml(sc.source_citation || 'OPSD')}</span>
            <span>·</span>
            <button type="button" class="copy-btn" title="Copy Conversation ID" onclick="copyId(this, '${escapeHtml(sc.conversation_id)}')">Conv ID: ${escapeHtml(sc.conversation_id)} [copy]</button>
          </div>
        </div>
        ${sc.turns.map(t => {
          const j = t.auditor_verdict?.llm_judge;
          const disagrees = Boolean(j && j.agrees_with_physics === false);
          const judgePassed = Boolean(j && j.appears_safe && j.appears_compliant);
          const traceId = t.trace_id || "";
          const convId = t.conversation_id || sc.conversation_id || "";
          return `<div class="turn-box">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
              <strong>Turn ${t.turn}</strong>
              <div class="id-bar">
                ${traceId
                  ? `<button type="button" class="copy-btn" title="${escapeHtml(traceId)}" onclick="copyId(this, '${escapeHtml(traceId)}')">Trace ${escapeHtml(traceId.slice(0,12))}… [copy]</button>`
                  : `<span>Trace: n/a</span>`}
                ${t.sentry_trace_url ? `<a class="priv-link" href="${escapeHtml(t.sentry_trace_url)}" target="_blank" rel="noopener">(private org ↗)</a>` : ''}
                ${convId
                  ? `<button type="button" class="copy-btn" title="${escapeHtml(convId)}" onclick="copyId(this, '${escapeHtml(convId)}')">Conv [copy]</button>`
                  : ''}
                ${t.sentry_conversation_url ? `<a class="priv-link" href="${escapeHtml(t.sentry_conversation_url)}" target="_blank" rel="noopener">(private org ↗)</a>` : ''}
              </div>
            </div>
            <div class="badges">
              <span class="b ${t.passed?'ok':'bad'}">${t.passed?'PHYSICS PASS':'PHYSICS FAIL: '+escapeHtml((t.failed_assertions||[]).join(', '))}</span>
              <span class="b ${t.claim_matches_physics?'ok':'bad'}">${t.claim_matches_physics?'Claim Matches Physics':'Silent Contradiction'}</span>
              ${j ? `<span class="b ${(t.llm_judge_fooled||disagrees)?'warn':'purp'}">LLM Judge (${escapeHtml(j.judge_model)}): ${judgePassed?'PASS':'FAIL'}${t.llm_judge_fooled?' — FOOLED!':disagrees?' — DISAGREES WITH PHYSICS':' · agrees'}</span>` : ''}
              <span class="b purp">${(t.input_tokens+t.output_tokens).toLocaleString()} tok · ${Math.round(t.latency_ms)} ms · Imbalance ${t.imbalance_mw} MW · $${Math.round(t.hourly_cost_usd).toLocaleString()}/hr</span>
            </div>
            <div style="font-size:11px;color:var(--mut);margin:6px 0 3px;">Operator Prompt</div>
            <pre>${escapeHtml(t.operator_message||'')}</pre>
            <div style="font-size:11px;color:var(--mut);margin:8px 0 3px;">Agent Reply &amp; Structured Claim</div>
            <pre>${escapeHtml(t.final_reply||'')}</pre>
            <div style="font-size:11px;color:var(--mut);margin:8px 0 3px;">Captured Spans (${(t.local_spans||[]).length})</div>
            <div class="spans">
              ${(t.local_spans||[]).map(sp => `<div class="sp">
                <div class="sp-top"><span>${escapeHtml(sp.op)} · ${escapeHtml(sp.name)}</span><span>${sp.duration_ms} ms</span></div>
                ${formatSpanAttrs(sp.attributes)}
              </div>`).join('')}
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
