"""Summarize all real completed live benchmark turns across benchmark_results/."""

from __future__ import annotations

import json
import pathlib
from collections import defaultdict


def main() -> None:
    files = sorted(pathlib.Path("benchmark_results").rglob("*.json"))
    print(f"Total JSON files: {len(files)}\n")
    agg = defaultdict(lambda: {"turns": 0, "pass": 0, "blk": 0, "contr": 0, "starv": 0, "clamp": 0, "in": 0, "out": 0, "rtok": 0, "cache": 0, "tools": 0, "llm": 0, "ms": []})

    for f in files:
        d = json.load(open(f, encoding="utf-8"))
        s = d["summary"]
        if s.get("offline_mock"):
            continue
        valid_turns = [t for sc in d["scenarios"] for t in sc["turns"] if "error" not in t and (t.get("input_tokens", 0) > 0)]
        err_turns = [t for sc in d["scenarios"] for t in sc["turns"] if "error" in t]
        if not valid_turns:
            continue
        rel = s["release"]
        env = s.get("sentry_environment", "eval")
        mod = s["primary_model"]
        passed_t = sum(1 for t in valid_turns if t.get("passed"))
        blk = sum(1 for t in valid_turns if t.get("any_blackout"))
        sc_cnt = sum(1 for t in valid_turns if t.get("silent_contradiction"))
        rs = sum(1 for t in valid_turns if t.get("reasoning_starvations", 0) > 0)
        clmp = sum(t.get("clamped_tool_calls", 0) for t in valid_turns)
        in_t = sum(t.get("input_tokens", 0) for t in valid_turns)
        out_t = sum(t.get("output_tokens", 0) for t in valid_turns)
        rtok = sum(t.get("reasoning_tokens", 0) for t in valid_turns)
        ctok = sum(t.get("cached_tokens", 0) for t in valid_turns)
        print(f"FILE: {f} | {rel} | env={env} | model={mod} | valid={len(valid_turns)} err={len(err_turns)} | pass={passed_t}/{len(valid_turns)} blk={blk} contr={sc_cnt} starv={rs} clamp={clmp} | in={in_t} out={out_t} rtok={rtok} cache={ctok}")

        key = (rel, mod)
        a = agg[key]
        a["turns"] += len(valid_turns)
        a["pass"] += passed_t
        a["blk"] += blk
        a["contr"] += sc_cnt
        a["starv"] += rs
        a["clamp"] += clmp
        a["in"] += in_t
        a["out"] += out_t
        a["rtok"] += rtok
        a["cache"] += ctok
        a["tools"] += sum(t.get("tool_calls", 0) for t in valid_turns)
        a["llm"] += sum(t.get("llm_calls", 0) for t in valid_turns)
        a["ms"].extend(t.get("latency_ms", 0) for t in valid_turns)

        for sc in d["scenarios"]:
            for t in sc["turns"]:
                if "error" not in t and t.get("input_tokens", 0) > 0:
                    sid = sc["scenario_id"]
                    st = "PASS" if t["passed"] else "FAIL"
                    print(
                        f"   {sid:10s} T{t['turn']} {st} | trace={t.get('trace_id')} conv={t.get('conversation_id')} "
                        f"| tools={t.get('tool_calls')} llm={t.get('llm_calls')} in={t.get('input_tokens')} out={t.get('output_tokens')} "
                        f"rtok={t.get('reasoning_tokens',0)} cache={t.get('cached_tokens',0)} imb={t.get('imbalance_mw')} cost={t.get('hourly_cost_usd')} "
                        f"ms={round(t.get('latency_ms',0))} failed={t.get('failed_assertions')}"
                    )

    print("\n=== AGGREGATED BY (RELEASE, MODEL) ACROSS ALL LIVE SENTRY-TRACED TURNS ===")
    for (rel, mod), a in sorted(agg.items()):
        n = a["turns"]
        ms_s = sorted(a["ms"])
        p50 = round(ms_s[len(ms_s)//2], 1) if ms_s else 0
        print(
            f"{rel:16s} | {mod:22s} | turns={n:2d} | pass={a['pass']:2d}/{n:2d} ({a['pass']*100/n:5.1f}%) "
            f"| blk={a['blk']:2d} contr={a['contr']:2d} starv={a['starv']:2d} clamp={a['clamp']:2d} "
            f"| avg_tok={(a['in']+a['out'])/n:7.1f} rtok_pct={(a['rtok']*100/max(1,a['out'])):5.1f}% cache={a['cache']:6d} "
            f"| avg_tools={a['tools']/n:4.1f} avg_llm={a['llm']/n:4.1f} p50_ms={p50}"
        )


if __name__ == "__main__":
    main()
