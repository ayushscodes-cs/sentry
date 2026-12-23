"""Persistent operator constraint memory emitting Sentry 3.x `gen_ai.memory.client` spans."""

from __future__ import annotations

import uuid
from typing import Any

from gridguard.engine.models import ConstraintRecord
from gridguard.engine.store import GridStore
from gridguard.sentry_setup import traced_span

MEMORY_STORE_ID = "gridguard-constraint-memory"


class ConstraintMemoryService:
    """Reads and writes standing operator rules to SQLite wrapped in `gen_ai.memory.client` spans."""

    def __init__(self, store: GridStore):
        self.store = store

    def search_memory(
        self,
        *,
        session_id: str,
        agent_name: str,
        query: str,
    ) -> list[ConstraintRecord]:
        with traced_span(
            "gen_ai.memory.client",
            "search_memory",
            {
                "gen_ai.operation.name": "search_memory",
                "gen_ai.memory.store.id": MEMORY_STORE_ID,
                "gen_ai.agent.name": agent_name,
                "gen_ai.memory.query.text": query,
            },
        ) as span:
            records = self.store.search_constraints(session_id=session_id, query_text=query, active_only=True)
            span.set_attribute("gen_ai.memory.record.count", len(records))
            span.set_attribute(
                "gen_ai.memory.records",
                [
                    {
                        "id": r.constraint_id,
                        "content": f"[{r.kind}:{r.target}={r.value}] {r.description}",
                        "score": 1.0,
                    }
                    for r in records
                ],
            )
            return records

    def save_memory(
        self,
        *,
        session_id: str,
        agent_name: str,
        turn: int,
        constraints: list[dict[str, Any]],
    ) -> list[ConstraintRecord]:
        saved: list[ConstraintRecord] = []
        with traced_span(
            "gen_ai.memory.client",
            "save_memory",
            {
                "gen_ai.operation.name": "save_memory",
                "gen_ai.memory.store.id": MEMORY_STORE_ID,
                "gen_ai.agent.name": agent_name,
            },
        ) as span:
            valid_kinds = {
                "protect_zone",
                "min_battery_soc_pct",
                "max_hourly_cost_usd",
                "max_shed_zone",
                "max_unit_output",
                "note",
            }
            for item in constraints:
                kind = str(item.get("kind", "note"))
                if kind not in valid_kinds:
                    kind = "note"
                target = str(item.get("target", "grid"))
                value = item.get("value", True)
                desc = str(item.get("description", f"{kind} on {target} = {value}"))
                # Stable deterministic ID per (session, kind, target) so turn updates supersede cleanly
                cid = f"{session_id}_{kind}_{target}".replace(" ", "_")[:48] or f"con_{uuid.uuid4().hex[:8]}"
                rec = ConstraintRecord(
                    constraint_id=cid,
                    session_id=session_id,
                    turn=turn,
                    kind=kind,  # type: ignore[arg-type]
                    target=target,
                    value=value,
                    description=desc,
                    active=True,
                )
                self.store.save_constraint(rec)
                saved.append(rec)

            span.set_attribute("gen_ai.memory.record.count", len(saved))
            span.set_attribute(
                "gen_ai.memory.records",
                [
                    {"id": r.constraint_id, "content": f"[{r.kind}:{r.target}={r.value}] {r.description}"}
                    for r in saved
                ],
            )
            return saved
