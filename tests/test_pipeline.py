"""End-to-end multi-agent pipeline and Sentry 3.x span tree verification tests."""

from __future__ import annotations

from pathlib import Path
import anyio

from gridguard.agents.orchestrator import GridGuardOrchestrator
from gridguard.config import Settings
from gridguard.engine.scenarios import SCENARIOS_BY_ID
from gridguard.engine.store import GridStore
from gridguard.sentry_setup import init_sentry


def test_full_multiturn_pipeline_and_sentry_span_hierarchy(tmp_path: Path):
    init_sentry()
    db_path = tmp_path / "pipeline.db"
    store = GridStore(db_path)
    settings = Settings(
        sentry_dsn="",
        db_path=str(db_path),
        offline_mock_llm=True,
        agent_profile="v1",
    )
    orch = GridGuardOrchestrator(store=store, settings=settings)

    scenario = SCENARIOS_BY_ID["MTM-01"]
    session_id = "sess_pipe_01"
    conv_id = "conv_pipe_01"
    store.init_session(session_id, scenario_id=scenario.scenario_id, overrides=scenario.initial_state_overrides)

    async def _run():
        # Turn 1
        res1 = await orch.run_turn(
            session_id=session_id,
            conversation_id=conv_id,
            turn_number=1,
            operator_message=scenario.turns[0].operator_message,
            scenario_id=scenario.scenario_id,
            profile_override="v1",
        )
        ops1 = [s["op"] for s in res1.local_spans]
        assert "gen_ai.invoke_agent" in ops1
        assert "gen_ai.memory.client" in ops1
        assert "gen_ai.chat" in ops1
        assert "gen_ai.handoff" in ops1
        assert "gen_ai.execute_tool" in ops1
        assert "db.sql.query" in ops1
        assert "gen_ai.decide" in ops1
        assert res1.tool_calls_count >= 2
        assert res1.llm_calls_count >= 3
        assert res1.auditor_verdict["grid_safe"] is False
        assert res1.reasoning_starvations >= 1
        assert res1.auditor_verdict["silent_contradiction"] is True

        # Turn 2 (exogenous crisis mutation — Inverter B trip!)
        res2 = await orch.run_turn(
            session_id=session_id,
            conversation_id=conv_id,
            turn_number=2,
            operator_message=scenario.turns[1].operator_message,
            scenario_id=scenario.scenario_id,
            world_mutation=scenario.turns[1].world_mutation,
            profile_override="v2",
        )
        assert res2.conversation_id == conv_id
        assert res2.trace_id != res1.trace_id
        assert res2.handoff_constraints_carried == res2.handoff_constraints_total
        assert res2.post_state["tick"] == 2
        assert res2.auditor_verdict["grid_safe"] is True
        assert res2.reasoning_starvations == 0
        # Dual gen_ai.decide spans (deterministic physics verifier + LLM judge)
        decide_spans = [s for s in res2.local_spans if s["op"] == "gen_ai.decide"]
        assert len(decide_spans) == 2
        # v2 composite tools should use fewer MCP tool calls than v1 atomic tools
        assert res2.tool_calls_count <= res1.tool_calls_count

    anyio.run(_run)
