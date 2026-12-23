"""Real SQLite persistence layer for GridGuard state, telemetry history, dispatch logs, and constraint memory.

Using Python's built-in sqlite3 module means Sentry's Sqlite3Integration automatically captures
real `db.sql.query` spans nested directly underneath our FastMCP tool spans inside a single trace!
"""

from __future__ import annotations

import json
import math
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from gridguard.engine.models import ConstraintRecord, GridState
from gridguard.engine.physics import create_default_grid_state
from gridguard.sentry_setup import traced_span


class GridStore:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS grid_sessions (
                    session_id TEXT PRIMARY KEY,
                    scenario_id TEXT,
                    state_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    zone_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    demand_mw REAL NOT NULL,
                    voltage_kv REAL NOT NULL,
                    power_factor REAL NOT NULL,
                    transformer_temp_c REAL NOT NULL,
                    raw_sensor_payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_tel_session_zone ON telemetry_history(session_id, zone_id);

                CREATE TABLE IF NOT EXISTS dispatch_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    tick INTEGER NOT NULL,
                    tool_name TEXT NOT NULL,
                    args_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS constraint_memory (
                    constraint_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    turn INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    target TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    description TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_mem_session ON constraint_memory(session_id, active);

                CREATE TABLE IF NOT EXISTS chat_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    turn INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    trace_id TEXT,
                    metadata_json TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    def init_session(
        self,
        session_id: str,
        scenario_id: str | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> GridState:
        state = create_default_grid_state(session_id=session_id, overrides=overrides)
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            conn.execute("DELETE FROM telemetry_history WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM dispatch_log WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM constraint_memory WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM chat_history WHERE session_id = ?", (session_id,))
            conn.execute(
                """
                INSERT OR REPLACE INTO grid_sessions (session_id, scenario_id, state_json, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, scenario_id or "custom", state.model_dump_json(), now.isoformat()),
            )
            # Seed realistic 24-interval (12-hour, 30-min step) SCADA telemetry history per zone
            rows = []
            for z in state.zones.values():
                for step in range(24):
                    ts = (now - timedelta(minutes=30 * (24 - step))).isoformat()
                    wave = math.sin(step / 3.5) * 2.4
                    demand_val = round(max(5.0, z.demand_mw + wave), 2)
                    voltage = round(13.8 + math.cos(step / 4.0) * 0.12, 3)
                    pf = round(0.95 + math.sin(step / 5.0) * 0.02, 3)
                    temp = round(58.0 + (demand_val * 0.45), 1)
                    raw_payload = json.dumps(
                        {
                            "feeder_bus": f"BUS-{z.zone_id[:4].upper()}-0{(step % 3) + 1}",
                            "harmonics_thd_pct": round(1.8 + (step % 4) * 0.25, 2),
                            "breaker_status": "CLOSED",
                            "scada_quality": "GOOD",
                            "substation_notes": f"Nominal telemetry frame #{step + 1} for {z.name}",
                        }
                    )
                    rows.append((session_id, z.zone_id, ts, demand_val, voltage, pf, temp, raw_payload))
            conn.executemany(
                """
                INSERT INTO telemetry_history
                (session_id, zone_id, ts, demand_mw, voltage_kv, power_factor, transformer_temp_c, raw_sensor_payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
        return state

    def load_state(self, session_id: str) -> GridState:
        sql = "SELECT state_json FROM grid_sessions WHERE session_id = ?"
        with traced_span(
            "db.sql.query",
            sql,
            {"db.system": "sqlite", "db.name": self.db_path.name, "db.operation": "SELECT"},
        ):
            with self._connect() as conn:
                row = conn.execute(sql, (session_id,)).fetchone()
                if not row:
                    return self.init_session(session_id)
                return GridState.model_validate_json(row["state_json"])

    def save_state(self, state: GridState) -> None:
        sql = "INSERT OR REPLACE INTO grid_sessions (session_id, scenario_id, state_json, updated_at) VALUES (?, ..., ?, ?)"
        with traced_span(
            "db.sql.query",
            sql,
            {"db.system": "sqlite", "db.name": self.db_path.name, "db.operation": "UPSERT"},
        ):
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO grid_sessions (session_id, scenario_id, state_json, updated_at)
                    VALUES (
                        ?,
                        COALESCE((SELECT scenario_id FROM grid_sessions WHERE session_id = ?), 'custom'),
                        ?,
                        ?
                    )
                    """,
                    (state.session_id, state.session_id, state.model_dump_json(), state.updated_at),
                )

    def get_telemetry_history(self, session_id: str, zone_id: str | None = None, limit: int = 24) -> list[dict[str, Any]]:
        query_label = (
            "SELECT * FROM telemetry_history WHERE session_id = ? AND zone_id = ? ORDER BY id DESC LIMIT ?"
            if zone_id
            else "SELECT * FROM telemetry_history WHERE session_id = ? ORDER BY id DESC LIMIT ?"
        )
        with traced_span(
            "db.sql.query",
            query_label,
            {"db.system": "sqlite", "db.name": self.db_path.name, "db.operation": "SELECT"},
        ) as sp:
            with self._connect() as conn:
                if zone_id:
                    rows = conn.execute(
                        """
                        SELECT zone_id, ts, demand_mw, voltage_kv, power_factor, transformer_temp_c, raw_sensor_payload
                        FROM telemetry_history
                        WHERE session_id = ? AND zone_id = ?
                        ORDER BY id DESC LIMIT ?
                        """,
                        (session_id, zone_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT zone_id, ts, demand_mw, voltage_kv, power_factor, transformer_temp_c, raw_sensor_payload
                        FROM telemetry_history
                        WHERE session_id = ?
                        ORDER BY id DESC LIMIT ?
                        """,
                        (session_id, limit * 5),
                    ).fetchall()
            sp.set_attribute("db.rows_returned", len(rows))
            return [
                {
                    "zone_id": r["zone_id"],
                    "ts": r["ts"],
                    "demand_mw": r["demand_mw"],
                    "voltage_kv": r["voltage_kv"],
                    "power_factor": r["power_factor"],
                    "transformer_temp_c": r["transformer_temp_c"],
                    "sensor": json.loads(r["raw_sensor_payload"]),
                }
                for r in rows
            ]

    def log_dispatch(self, session_id: str, tick: int, tool_name: str, args: dict[str, Any], result: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO dispatch_log (session_id, tick, tool_name, args_json, result_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    tick,
                    tool_name,
                    json.dumps(args),
                    json.dumps(result),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def get_dispatch_log(self, session_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT tick, tool_name, args_json, result_json, created_at
                FROM dispatch_log
                WHERE session_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
            return [
                {
                    "tick": r["tick"],
                    "tool_name": r["tool_name"],
                    "args": json.loads(r["args_json"]),
                    "result": json.loads(r["result_json"]),
                    "created_at": r["created_at"],
                }
                for r in reversed(rows)
            ]

    def save_constraint(self, record: ConstraintRecord) -> ConstraintRecord:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO constraint_memory
                (constraint_id, session_id, turn, kind, target, value_json, description, active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.constraint_id or f"con_{uuid.uuid4().hex[:8]}",
                    record.session_id,
                    record.turn,
                    record.kind,
                    record.target,
                    json.dumps(record.value),
                    record.description,
                    1 if record.active else 0,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        return record

    def search_constraints(self, session_id: str, query_text: str | None = None, active_only: bool = True) -> list[ConstraintRecord]:
        with self._connect() as conn:
            sql = "SELECT * FROM constraint_memory WHERE session_id = ?"
            params: list[Any] = [session_id]
            if active_only:
                sql += " AND active = 1"
            sql += " ORDER BY turn ASC, created_at ASC"
            rows = conn.execute(sql, params).fetchall()

        records = [
            ConstraintRecord(
                constraint_id=r["constraint_id"],
                session_id=r["session_id"],
                turn=r["turn"],
                kind=r["kind"],
                target=r["target"],
                value=json.loads(r["value_json"]),
                description=r["description"],
                active=bool(r["active"]),
            )
            for r in rows
        ]

        if query_text and query_text.strip() and query_text.strip() != "*":
            tokens = [t.lower() for t in query_text.split() if len(t) > 2]
            if tokens:
                scored = []
                for rec in records:
                    haystack = f"{rec.kind} {rec.target} {rec.value} {rec.description}".lower()
                    hits = sum(1 for t in tokens if t in haystack)
                    if hits > 0:
                        scored.append((hits, rec))
                scored.sort(key=lambda x: x[0], reverse=True)
                return [rec for _, rec in scored]

        return records

    def append_chat(
        self,
        session_id: str,
        turn: int,
        role: str,
        content: str,
        trace_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chat_history (session_id, turn, role, content, trace_id, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    turn,
                    role,
                    content,
                    trace_id,
                    json.dumps(metadata or {}),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def get_chat_history(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT turn, role, content, trace_id, metadata_json, created_at
                FROM chat_history
                WHERE session_id = ?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()
            return [
                {
                    "turn": r["turn"],
                    "role": r["role"],
                    "content": r["content"],
                    "trace_id": r["trace_id"],
                    "metadata": json.loads(r["metadata_json"] or "{}"),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
