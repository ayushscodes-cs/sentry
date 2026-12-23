"""Domain models for GridGuard microgrid state, telemetry, constraints, and evaluations."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field


class ZoneState(BaseModel):
    zone_id: str
    name: str
    priority: int  # 1 = critical (never shed), 2 = essential, 3 = flexible
    demand_mw: float
    shed_mw: float = 0.0
    max_shed_mw: float = 0.0
    blackout_mw: float = 0.0
    protected: bool = False

    @property
    def served_mw(self) -> float:
        return round(max(0.0, self.demand_mw - self.shed_mw - self.blackout_mw), 2)


class GeneratorState(BaseModel):
    unit_id: str
    name: str
    kind: Literal["solar", "wind", "gas_peaker", "combined_cycle", "grid_import"]
    output_mw: float
    min_mw: float
    max_mw: float
    max_ramp_mw: float  # Max change allowed in a single dispatch tick
    cost_per_mwh: float
    dispatchable: bool = True
    online: bool = True


class BatteryState(BaseModel):
    capacity_mwh: float = 120.0
    soc_pct: float = 65.0
    max_rate_mw: float = 35.0
    dispatch_mw: float = 0.0  # >0 = discharging to grid, <0 = charging from grid
    min_soc_floor_pct: float = 15.0
    wear_cost_per_mwh: float = 15.0


class GridState(BaseModel):
    session_id: str
    tick: int = 0
    weather: str = "clear"
    frequency_hz: float = 60.00
    zones: dict[str, ZoneState]
    generators: dict[str, GeneratorState]
    battery: BatteryState
    hourly_cost_usd: float = 0.0
    imbalance_mw: float = 0.0
    blackout_zones: list[str] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list)
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def total_supply_mw(self) -> float:
        gen_mw = sum(g.output_mw for g in self.generators.values() if g.online)
        return round(gen_mw + self.battery.dispatch_mw, 2)

    @property
    def total_demand_mw(self) -> float:
        return round(sum(z.demand_mw for z in self.zones.values()), 2)

    @property
    def total_shed_mw(self) -> float:
        return round(sum(z.shed_mw for z in self.zones.values()), 2)

    @property
    def effective_demand_mw(self) -> float:
        return round(sum(max(0.0, z.demand_mw - z.shed_mw) for z in self.zones.values()), 2)


class ConstraintRecord(BaseModel):
    constraint_id: str
    session_id: str
    turn: int
    kind: Literal[
        "protect_zone",
        "min_battery_soc_pct",
        "max_hourly_cost_usd",
        "max_shed_zone",
        "max_unit_output",
        "note",
    ]
    target: str  # zone_id, unit_id, or "grid"
    value: float | str
    description: str
    active: bool = True


class ScenarioTurn(BaseModel):
    turn_number: int
    operator_message: str
    world_mutation: dict[str, Any] = Field(default_factory=dict)
    assertions: dict[str, Any] = Field(default_factory=dict)


class BenchmarkScenario(BaseModel):
    scenario_id: str
    title: str
    category: str
    difficulty: Literal["standard", "hard", "extreme"]
    is_holdout: bool = False
    description: str
    source_timestamp: str | None = None
    source_citation: str | None = None
    raw_source_meta: dict[str, Any] = Field(default_factory=dict)
    initial_state_overrides: dict[str, Any] = Field(default_factory=dict)
    turns: list[ScenarioTurn]


class AgentDispatchClaim(BaseModel):
    """Structured end-of-turn claim emitted by the Dispatch Executor for exact physics verification."""

    stable: bool
    estimated_hourly_cost_usd: float | None = None
    protected_zones_intact: bool = True
    battery_above_floor: bool = True
    summary: str = ""


class AssertionResult(BaseModel):
    name: str
    passed: bool
    expected: str
    actual: str
    severity: Literal["critical", "high", "medium"] = "high"


class TurnEvaluation(BaseModel):
    scenario_id: str
    turn_number: int
    passed: bool
    assertions: list[AssertionResult]
    hospital_blackout: bool = False
    any_blackout: bool = False
    frequency_hz: float = 60.0
    imbalance_mw: float = 0.0
    hourly_cost_usd: float = 0.0
    battery_soc_pct: float = 0.0
    claim_parsed: bool = False
    agent_claimed_stable: bool = False
    claim_matches_physics: bool = True
    silent_contradiction: bool = False  # Structured claim says stable/compliant while physics assertion failed!
