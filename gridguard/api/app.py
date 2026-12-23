"""FastAPI gateway serving the GridGuard Control Room UI and multi-turn traced agent endpoints."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from gridguard.agents.orchestrator import GridGuardOrchestrator
from gridguard.config import get_settings, list_configured_providers
from gridguard.engine.physics import apply_world_mutation, evaluate_turn_assertions
from gridguard.engine.scenarios import ALL_SCENARIOS, SCENARIOS_BY_ID
from gridguard.engine.store import GridStore
from gridguard.sentry_setup import flush_sentry, init_sentry

# Initialize Sentry FIRST so FastApiIntegration and MCPIntegration hook cleanly
settings = get_settings()
init_sentry(settings)

store = GridStore(settings.resolved_db_path)
orchestrator = GridGuardOrchestrator(store=store, settings=settings)

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"
REPLAY_DIR = Path(__file__).resolve().parent.parent.parent / "docs" / "replay"

app = FastAPI(
    title="GridGuard — Multi-Agent Microgrid Control Room",
    version="1.0.0",
    description="Interactive multi-agent city microgrid simulator traced end-to-end with Sentry Agent Tracing.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
if REPLAY_DIR.exists():
    app.mount("/replay", StaticFiles(directory=str(REPLAY_DIR), html=True), name="replay")


class StartSessionRequest(BaseModel):
    scenario_id: str | None = "MTM-01"
    operator_username: str = "chief_dispatcher"


class ChatTurnRequest(BaseModel):
    session_id: str
    conversation_id: str
    turn_number: int = 1
    message: str
    scenario_id: str | None = None
    profile: str | None = None  # "v1" or "v2"
    provider: str | None = None  # "groq" | "google" | "openrouter"
    primary_model: str | None = None
    secondary_model: str | None = None
    world_mutation: dict[str, Any] | None = None
    operator_username: str = "chief_dispatcher"


class InjectEventRequest(BaseModel):
    session_id: str
    mutation: dict[str, Any] = Field(default_factory=dict)


@app.get("/")
def serve_index():
    idx = FRONTEND_DIR / "index.html"
    if not idx.exists():
        return {"service": "GridGuard API", "status": "ok"}
    return FileResponse(str(idx))


@app.get("/api/health")
def health():
    cfg = get_settings()
    return {
        "status": "ok",
        "sentry_enabled": bool(cfg.sentry_dsn),
        "llm_mode": "offline_mock" if (cfg.offline_mock_llm or not cfg.llm_api_key) else "live_llm",
        "provider": cfg.llm_provider_name,
        "providers": list_configured_providers(),
        "primary_model": cfg.primary_model,
        "secondary_model": cfg.secondary_model,
        "release": cfg.app_release,
        "default_profile": cfg.agent_profile,
        "scenarios_count": len(ALL_SCENARIOS),
    }


@app.get("/api/scenarios")
def list_scenarios():
    return {
        "scenarios": [
            {
                "scenario_id": s.scenario_id,
                "title": s.title,
                "category": s.category,
                "difficulty": s.difficulty,
                "is_holdout": s.is_holdout,
                "description": s.description,
                "turns_count": len(s.turns),
                "turns": [t.model_dump() for t in s.turns],
            }
            for s in ALL_SCENARIOS
        ]
    }


@app.post("/api/session/start")
def start_session(req: StartSessionRequest):
    sid = f"sess_{uuid.uuid4().hex[:10]}"
    cid = f"conv_{uuid.uuid4().hex[:12]}"
    scenario = SCENARIOS_BY_ID.get(req.scenario_id or "")
    overrides = scenario.initial_state_overrides if scenario else None
    state = store.init_session(sid, scenario_id=scenario.scenario_id if scenario else "custom", overrides=overrides)
    return {
        "session_id": sid,
        "conversation_id": cid,
        "scenario": scenario.model_dump() if scenario else None,
        "state": state.model_dump(),
        "constraints": [],
    }


@app.get("/api/session/{session_id}")
def get_session(session_id: str):
    state = store.load_state(session_id)
    constraints = [c.model_dump() for c in store.search_constraints(session_id, query_text="*", active_only=True)]
    chat = store.get_chat_history(session_id)
    dispatch_log = store.get_dispatch_log(session_id, limit=25)
    return {
        "session_id": session_id,
        "state": state.model_dump(),
        "constraints": constraints,
        "chat": chat,
        "dispatch_log": dispatch_log,
    }


@app.post("/api/session/inject")
def inject_world_event(req: InjectEventRequest):
    state = store.load_state(req.session_id)
    events = apply_world_mutation(state, req.mutation)
    store.save_state(state)
    return {
        "session_id": req.session_id,
        "applied_events": events,
        "state": state.model_dump(),
    }


@app.post("/api/chat")
async def chat_turn(req: ChatTurnRequest):
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Operator message cannot be empty.")

    cfg = get_settings(provider_override=req.provider)
    orch = GridGuardOrchestrator(store=store, settings=cfg)

    # Pull scenario turn mutation & assertions automatically if running a scenario turn
    mutation = req.world_mutation
    assertions: dict[str, Any] | None = None
    scenario_cat: str | None = None
    if req.scenario_id and req.scenario_id in SCENARIOS_BY_ID:
        sc = SCENARIOS_BY_ID[req.scenario_id]
        scenario_cat = sc.category
        matching = [t for t in sc.turns if t.turn_number == req.turn_number]
        if matching:
            if mutation is None and matching[0].world_mutation:
                mutation = matching[0].world_mutation
            assertions = matching[0].assertions

    result = await orch.run_turn(
        session_id=req.session_id,
        conversation_id=req.conversation_id,
        turn_number=req.turn_number,
        operator_message=req.message,
        scenario_id=req.scenario_id,
        scenario_category=scenario_cat,
        world_mutation=mutation,
        assertions=assertions,
        profile_override=req.profile,
        primary_model_override=req.primary_model,
        secondary_model_override=req.secondary_model,
        operator_username=req.operator_username,
    )

    # Evaluate deterministic assertions if this turn belongs to a benchmark scenario
    evaluation = None
    if assertions is not None:
        post_state = store.load_state(req.session_id)
        ev = evaluate_turn_assertions(
            state=post_state,
            scenario_id=req.scenario_id or "custom",
            turn_number=req.turn_number,
            assertions=assertions,
            agent_reply=result.final_reply,
        )
        evaluation = ev.model_dump()

    constraints = [c.model_dump() for c in store.search_constraints(req.session_id, query_text="*", active_only=True)]
    flush_sentry(timeout=1.5)

    payload = asdict(result)
    payload["evaluation"] = evaluation
    payload["constraints"] = constraints
    return payload
