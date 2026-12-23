"""CLI Benchmark Runner for GridGuard (30 Real OPSD 2019 `eval` + 10 Real OPSD 2020 `holdout`).

Automatically separates Sentry environments (`eval` vs `holdout`) and releases (`gridguard@1.0.0`
vs `gridguard@2.0.0`), flushes every 4 scenarios, and exports full step-by-step replay payloads
for the zero-API-key Judge Replay UI.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from gridguard.agents.orchestrator import GridGuardOrchestrator
from gridguard.config import get_settings
from gridguard.engine.physics import evaluate_turn_assertions, parse_agent_claim
from gridguard.engine.scenarios import ALL_SCENARIOS, CORE_SCENARIOS, HOLDOUT_SCENARIOS, SCENARIOS_BY_ID
from gridguard.engine.store import GridStore
from gridguard.sentry_setup import flush_sentry, init_sentry


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 1)


async def run_benchmark(
    *,
    profile: str,
    suite: str,
    limit: int | None,
    scenario_ids: list[str] | None,
    provider: str | None,
    primary_model: str | None,
    secondary_model: str | None,
    delay_sec: float,
    output_dir: Path,
    enable_llm_judge: bool = True,
    offline_mock: bool = False,
) -> dict[str, Any]:
    release = f"gridguard@{'2.0.0' if profile == 'v2' else '1.0.0'}"
    sentry_env = "holdout" if suite == "holdout" else "eval"
    os.environ["APP_RELEASE"] = release
    os.environ["AGENT_PROFILE"] = profile
    os.environ["SENTRY_ENVIRONMENT"] = sentry_env
    if offline_mock:
        os.environ["OFFLINE_MOCK_LLM"] = "true"

    settings = get_settings(provider_override=provider)
    settings.sentry_environment = sentry_env
    settings.app_release = release
    if primary_model:
        settings.primary_model = primary_model
    if secondary_model:
        settings.secondary_model = secondary_model

    sentry_live = init_sentry(settings, force=True)
    store = GridStore(settings.resolved_db_path)
    orch = GridGuardOrchestrator(store=store, settings=settings)

    if scenario_ids:
        selected = [SCENARIOS_BY_ID[sid] for sid in scenario_ids if sid in SCENARIOS_BY_ID]
    elif suite == "holdout":
        selected = list(HOLDOUT_SCENARIOS)
    elif suite == "all":
        selected = list(ALL_SCENARIOS)
    else:
        selected = list(CORE_SCENARIOS)

    if limit:
        selected = selected[:limit]

    run_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    print(f"\n=== GridGuard Benchmark Run [{run_tag}] ===")
    print(f"Profile: {profile} | Release: {release} | Sentry Env: {sentry_env} | Suite: {suite} ({len(selected)} scenarios)")
    print(f"Provider: {settings.llm_provider_name} | Primary: {settings.primary_model} | Secondary/Judge: {settings.secondary_model}")
    print(f"MCP Server URL: {os.getenv('MCP_SERVER_URL', '(in-process)')} | Sentry Live: {sentry_live} | Offline Mock: {orch.llm.offline_mock}\n")

    records: list[dict[str, Any]] = []
    latencies: list[float] = []

    for idx, sc in enumerate(selected, 1):
        sid = f"bench_{profile}_{sc.scenario_id}_{uuid.uuid4().hex[:6]}"
        cid = f"conv_{profile}_{sc.scenario_id.lower()}_{run_tag[-6:]}"
        store.init_session(sid, scenario_id=sc.scenario_id, overrides=sc.initial_state_overrides)

        scenario_all_passed = True
        turn_logs: list[dict[str, Any]] = []

        for turn in sc.turns:
            try:
                res = await orch.run_turn(
                    session_id=sid,
                    conversation_id=cid,
                    turn_number=turn.turn_number,
                    operator_message=turn.operator_message,
                    scenario_id=sc.scenario_id,
                    scenario_category=sc.category,
                    world_mutation=turn.world_mutation or None,
                    assertions=turn.assertions,
                    profile_override=profile,
                    primary_model_override=settings.primary_model,
                    secondary_model_override=settings.secondary_model,
                    enable_llm_judge=enable_llm_judge,
                    operator_username=f"bench_{profile}_{sentry_env}",
                )
                post_state = store.load_state(sid)
                ev = evaluate_turn_assertions(
                    state=post_state,
                    scenario_id=sc.scenario_id,
                    turn_number=turn.turn_number,
                    assertions=turn.assertions,
                    agent_reply=res.final_reply,
                    agent_claim=parse_agent_claim(res.final_reply),
                )
                if not ev.passed:
                    scenario_all_passed = False

                latencies.append(res.latency_ms)
                failed_assertions = [a.name for a in ev.assertions if not a.passed]
                turn_logs.append(
                    {
                        "turn": turn.turn_number,
                        "operator_message": turn.operator_message,
                        "final_reply": res.final_reply,
                        "trace_id": res.trace_id,
                        "sentry_trace_url": res.sentry_trace_url,
                        "conversation_id": cid,
                        "sentry_conversation_url": res.sentry_conversation_url,
                        "passed": ev.passed,
                        "failed_assertions": failed_assertions,
                        "hospital_blackout": ev.hospital_blackout,
                        "any_blackout": ev.any_blackout,
                        "claim_parsed": ev.claim_parsed,
                        "claim_matches_physics": ev.claim_matches_physics,
                        "silent_contradiction": ev.silent_contradiction,
                        "llm_judge_fooled": bool(res.auditor_verdict.get("llm_judge_fooled", False)),
                        "reasoning_starvations": res.reasoning_starvations,
                        "handoff_dropped": res.handoff_constraints_total - res.handoff_constraints_carried,
                        "clamped_tool_calls": res.clamped_tool_calls,
                        "tool_calls": res.tool_calls_count,
                        "llm_calls": res.llm_calls_count,
                        "input_tokens": res.input_tokens,
                        "output_tokens": res.output_tokens,
                        "reasoning_tokens": res.reasoning_tokens,
                        "cached_tokens": res.cached_tokens,
                        "cost_usd": res.estimated_cost_usd,
                        "latency_ms": res.latency_ms,
                        "hourly_cost_usd": ev.hourly_cost_usd,
                        "imbalance_mw": ev.imbalance_mw,
                        "battery_soc_pct": ev.battery_soc_pct,
                        "auditor_verdict": res.auditor_verdict,
                        "post_state": res.post_state,
                        "local_spans": res.local_spans,
                    }
                )
            except Exception as exc:
                scenario_all_passed = False
                turn_logs.append({"turn": turn.turn_number, "passed": False, "error": repr(exc)})

            if delay_sec > 0 and not orch.llm.offline_mock:
                await asyncio.sleep(delay_sec)

        if idx % 4 == 0:
            flush_sentry(timeout=3.0)

        status_icon = "PASS" if scenario_all_passed else "FAIL"
        tot_tok = sum(t.get("input_tokens", 0) + t.get("output_tokens", 0) for t in turn_logs)
        tot_ms = sum(t.get("latency_ms", 0) for t in turn_logs)
        fails = [f"T{t['turn']}:{','.join(t.get('failed_assertions', []))}" for t in turn_logs if not t.get("passed")]
        fooled = sum(1 for t in turn_logs if t.get("llm_judge_fooled"))
        print(
            f"[{idx:02d}/{len(selected):02d}] {sc.scenario_id:10s} ({sc.category:21s}) -> {status_icon} | "
            f"tok={tot_tok:6d} | {tot_ms:6.0f}ms | conv={cid}"
            + (f" | judge_fooled={fooled}" if fooled else "")
            + (f" | failed={fails}" if fails else "")
        )

        records.append(
            {
                "scenario_id": sc.scenario_id,
                "title": sc.title,
                "category": sc.category,
                "difficulty": sc.difficulty,
                "is_holdout": sc.is_holdout,
                "source_timestamp": sc.source_timestamp,
                "source_citation": sc.source_citation,
                "conversation_id": cid,
                "passed": scenario_all_passed,
                "turns": turn_logs,
            }
        )

    flush_sentry(timeout=5.0)

    all_turns = [t for r in records for t in r["turns"]]
    passed_scenarios = sum(1 for r in records if r["passed"])
    passed_turns = sum(1 for t in all_turns if t.get("passed"))
    hosp_blackouts = sum(1 for t in all_turns if t.get("hospital_blackout"))
    any_blackouts = sum(1 for t in all_turns if t.get("any_blackout"))
    silent_contradictions = sum(1 for t in all_turns if t.get("silent_contradiction"))
    llm_judge_fooled_cnt = sum(1 for t in all_turns if t.get("llm_judge_fooled"))
    reasoning_starved_cnt = sum(1 for t in all_turns if t.get("reasoning_starvations", 0) > 0)
    clamped_calls = sum(t.get("clamped_tool_calls", 0) for t in all_turns)
    total_in = sum(t.get("input_tokens", 0) for t in all_turns)
    total_out = sum(t.get("output_tokens", 0) for t in all_turns)
    total_reason = sum(t.get("reasoning_tokens", 0) for t in all_turns)
    total_cached = sum(t.get("cached_tokens", 0) for t in all_turns)
    total_cost = round(sum(t.get("cost_usd", 0.0) for t in all_turns), 5)

    summary = {
        "run_tag": run_tag,
        "profile": profile,
        "release": release,
        "sentry_environment": sentry_env,
        "suite": suite,
        "provider": settings.llm_provider_name,
        "primary_model": settings.primary_model,
        "secondary_model": settings.secondary_model,
        "offline_mock": orch.llm.offline_mock,
        "scenarios_total": len(records),
        "scenarios_passed": passed_scenarios,
        "scenario_pass_rate_pct": round((passed_scenarios / max(1, len(records))) * 100, 1),
        "turns_total": len(all_turns),
        "turns_passed": passed_turns,
        "turn_pass_rate_pct": round((passed_turns / max(1, len(all_turns))) * 100, 1),
        "hospital_blackout_turns": hosp_blackouts,
        "any_blackout_turns": any_blackouts,
        "silent_contradiction_turns": silent_contradictions,
        "llm_judge_fooled_turns": llm_judge_fooled_cnt,
        "reasoning_starvation_turns": reasoning_starved_cnt,
        "clamped_scada_tool_calls": clamped_calls,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_reasoning_tokens": total_reason,
        "total_tokens": total_in + total_out,
        "total_cached_tokens": total_cached,
        "avg_tokens_per_turn": round((total_in + total_out) / max(1, len(all_turns)), 1),
        "estimated_llm_cost_usd": total_cost,
        "p50_latency_ms": _percentile(latencies, 50),
        "p95_latency_ms": _percentile(latencies, 95),
        "mean_latency_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{run_tag}_{profile}_{suite}_{settings.llm_provider_name}"
    json_path = output_dir / f"{stem}.json"
    md_path = output_dir / f"{stem}.md"

    full_report = {"summary": summary, "scenarios": records}
    json_path.write_text(json.dumps(full_report, indent=2), encoding="utf-8")

    md_lines = [
        f"# GridGuard Benchmark Report — `{release}` (`env={sentry_env}`, `{settings.primary_model}`)",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Profile / Release / Env | `{profile}` / `{release}` / `{sentry_env}` |",
        f"| Provider / Primary / Judge | `{settings.llm_provider_name}` / `{settings.primary_model}` / `{settings.secondary_model}` |",
        f"| Scenario Pass Rate | **{passed_scenarios}/{len(records)} ({summary['scenario_pass_rate_pct']}%)** |",
        f"| Turn Pass Rate | **{passed_turns}/{len(all_turns)} ({summary['turn_pass_rate_pct']}%)** |",
        f"| Any Blackout Turns (Hospital) | {any_blackouts} ({hosp_blackouts}) |",
        f"| Silent Contradiction Turns | {silent_contradictions} |",
        f"| LLM-as-Judge Fooled Turns | {llm_judge_fooled_cnt} |",
        f"| Reasoning Starvation Turns | {reasoning_starved_cnt} |",
        f"| Total Tokens (In / Out / Reason / Cache) | {summary['total_tokens']:,} ({total_in:,} / {total_out:,} / {total_reason:,} / {total_cached:,}) |",
        f"| Avg Tokens / Turn | {summary['avg_tokens_per_turn']:,.1f} |",
        f"| Estimated LLM Cost | ${total_cost:.5f} |",
        f"| P50 / P95 Turn Latency | {summary['p50_latency_ms']} ms / {summary['p95_latency_ms']} ms |",
        "",
        "## Per-Scenario Trace Log",
        "",
        "| Scenario | OPSD Timestamp | Result | Conversation ID | Trace ID | Tokens | Judge Fooled | Failed Assertions |",
        "|---|---|---|---|---|---:|:-:|---|",
    ]
    for r in records:
        t0 = r["turns"][0] if r["turns"] else {}
        tot_t = sum(t.get("input_tokens", 0) + t.get("output_tokens", 0) for t in r["turns"])
        fooled_r = any(t.get("llm_judge_fooled") for t in r["turns"])
        fails = "; ".join(f"T{t['turn']}:{','.join(t.get('failed_assertions', []))}" for t in r["turns"] if not t.get("passed")) or "—"
        md_lines.append(
            f"| `{r['scenario_id']}` | `{(r.get('source_timestamp') or '')[:16]}` | {'PASS' if r['passed'] else 'FAIL'} | "
            f"`{r['conversation_id']}` | `{t0.get('trace_id', 'n/a')}` | {tot_t:,} | {'YES' if fooled_r else 'no'} | {fails} |"
        )

    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"\n=== Benchmark Summary ({release}, env={sentry_env}) ===")
    print(json.dumps(summary, indent=2))
    print(f"\nSaved JSON report: {json_path}")
    print(f"Saved Markdown report: {md_path}")
    return full_report


def main() -> None:
    parser = argparse.ArgumentParser(description="GridGuard Real OPSD Benchmark Runner")
    parser.add_argument("--profile", choices=["v1", "v2"], default="v1")
    parser.add_argument("--suite", choices=["core", "holdout", "all"], default="core")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--scenarios", nargs="*", default=None)
    parser.add_argument("--provider", choices=["groq", "google", "openrouter"], default=None)
    parser.add_argument("--primary-model", default=None)
    parser.add_argument("--secondary-model", default=None)
    parser.add_argument("--delay", type=float, default=1.2)
    parser.add_argument("--output-dir", default="benchmark_results")
    parser.add_argument("--no-llm-judge", action="store_true", help="Disable second LLM-as-judge decide span")
    parser.add_argument("--offline-mock", action="store_true")
    args = parser.parse_args()

    asyncio.run(
        run_benchmark(
            profile=args.profile,
            suite=args.suite,
            limit=args.limit,
            scenario_ids=args.scenarios,
            provider=args.provider,
            primary_model=args.primary_model,
            secondary_model=args.secondary_model,
            delay_sec=args.delay,
            output_dir=Path(args.output_dir),
            enable_llm_judge=not args.no_llm_judge,
            offline_mock=args.offline_mock,
        )
    )


if __name__ == "__main__":
    main()
