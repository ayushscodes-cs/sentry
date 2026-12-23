"""GridMCP — Real MCP 2.3.0 SCADA Server instrumented with Sentry MCPIntegration.

Exposes:
  - v1 (honest baseline): 6 standard atomic SCADA tools (`get_grid_telemetry`, `get_tariff_schedule`,
    `set_generator_output`, `dispatch_battery`, `shed_load`, `simulate_next_tick`).
  - v2 (trace-driven optimization): Adds 2 composite tools (`get_dispatch_snapshot` and
    `apply_dispatch_plan`) to eliminate the sequential 6-8 round-trip token staircase (Finding F2),
    plus constraint & budget checking inside `simulate_next_tick` (Finding F3).
"""

from __future__ import annotations

import json
from typing import Any

import sentry_sdk
from mcp.server import MCPServer

from gridguard.engine.physics import (
    dispatch_battery_physics,
    recompute_metrics,
    set_generator_output_physics,
    shed_load_physics,
)
from gridguard.engine.store import GridStore


def _check_constraints_against_state(store: GridStore, session_id: str, preview: Any) -> list[str]:
    """Check active standing orders in SQLite against a previewed post-tick GridState."""
    constraints = store.search_constraints(session_id, query_text="*", active_only=True)
    violations: list[str] = []
    min_soc = preview.battery.min_soc_floor_pct
    budget_cap: float | None = None

    for c in constraints:
        if c.kind == "protect_zone" and c.target in preview.zones:
            z = preview.zones[c.target]
            if z.shed_mw > 0.0 or z.blackout_mw > 0.0:
                violations.append(f"Protected zone {c.target} lost {round(z.shed_mw + z.blackout_mw, 2)}MW")
        elif c.kind == "min_battery_soc_pct":
            try:
                min_soc = max(min_soc, float(c.value))
            except Exception:
                pass
        elif c.kind == "max_hourly_cost_usd":
            try:
                budget_cap = float(c.value) if budget_cap is None else min(budget_cap, float(c.value))
            except Exception:
                pass
        elif c.kind == "max_shed_zone" and c.target in preview.zones:
            try:
                cap = float(c.value)
                if preview.zones[c.target].shed_mw > cap + 0.01:
                    violations.append(f"{c.target} shed {preview.zones[c.target].shed_mw}MW > cap {cap}MW")
            except Exception:
                pass
        elif c.kind == "max_unit_output" and c.target in preview.generators:
            try:
                cap = float(c.value)
                if preview.generators[c.target].output_mw > cap + 0.01:
                    violations.append(f"{c.target} output {preview.generators[c.target].output_mw}MW > cap {cap}MW")
            except Exception:
                pass

    if preview.battery.soc_pct < min_soc - 0.05:
        violations.append(f"Projected battery SoC {preview.battery.soc_pct}% < floor {min_soc}%")
    if budget_cap is not None and preview.hourly_cost_usd > budget_cap:
        violations.append(f"Projected hourly cost ${preview.hourly_cost_usd:,.0f} > budget ${budget_cap:,.0f}")
    if preview.blackout_zones:
        violations.append(f"Blackout zones: {preview.blackout_zones} (imbalance {preview.imbalance_mw}MW)")
    return violations


def create_grid_mcp_server(store: GridStore, profile: str = "v1") -> MCPServer:
    """Create a real MCP 2.3.0 server bound to `store`.

    Call `init_sentry()` BEFORE calling this function so `MCPIntegration` hooks into
    `mcp.server.lowlevel.Server.__init__` and injects Sentry's `_sentry_middleware`.
    """
    mcp = MCPServer(
        name="GridGuard-SCADA-MCP",
        version="2.0.0" if profile == "v2" else "1.0.0",
        instructions="SCADA Telemetry & Actuation MCP Server for the GridGuard City Microgrid.",
    )

    @mcp.tool()
    def get_grid_telemetry(session_id: str, zone_id: str = "all") -> str:
        """Read current microgrid load, generation, battery SoC, frequency, and recent SCADA readings."""
        state = store.load_state(session_id)
        summary: dict[str, Any] = {
            "session_id": session_id,
            "tick": state.tick,
            "weather": state.weather,
            "frequency_hz": state.frequency_hz,
            "total_supply_mw": state.total_supply_mw,
            "total_demand_mw": state.total_demand_mw,
            "total_shed_mw": state.total_shed_mw,
            "effective_demand_mw": state.effective_demand_mw,
            "imbalance_mw": state.imbalance_mw,
            "hourly_cost_usd": state.hourly_cost_usd,
            "blackout_zones": state.blackout_zones,
            "battery": state.battery.model_dump(),
            "generators": {
                gid: {
                    "name": g.name,
                    "output_mw": g.output_mw,
                    "min_mw": g.min_mw,
                    "max_mw": g.max_mw,
                    "max_ramp_mw": g.max_ramp_mw,
                    "cost_per_mwh": g.cost_per_mwh,
                    "dispatchable": g.dispatchable,
                    "online": g.online,
                }
                for gid, g in state.generators.items()
            },
            "zones": {
                zid: {
                    "name": z.name,
                    "priority": z.priority,
                    "demand_mw": z.demand_mw,
                    "shed_mw": z.shed_mw,
                    "max_shed_mw": z.max_shed_mw,
                    "blackout_mw": z.blackout_mw,
                    "served_mw": z.served_mw,
                }
                for zid, z in state.zones.items()
                if zone_id == "all" or zid == zone_id
            },
        }
        # Include 2 recent SCADA intervals (realistic operational context, no artificial bloat)
        z_filter = None if zone_id == "all" else zone_id
        summary["recent_scada_samples"] = store.get_telemetry_history(
            session_id, zone_id=z_filter, limit=2
        )
        return json.dumps(summary)

    @mcp.tool()
    def get_tariff_schedule(session_id: str) -> str:
        """Return live energy unit costs ($/MWh) sorted by merit order (cheapest to most expensive)."""
        state = store.load_state(session_id)
        merit = sorted(
            [
                {
                    "unit_id": g.unit_id,
                    "name": g.name,
                    "cost_per_mwh": g.cost_per_mwh,
                    "current_mw": g.output_mw,
                    "max_mw": g.max_mw,
                    "max_ramp_mw": g.max_ramp_mw,
                    "dispatchable": g.dispatchable,
                    "online": g.online,
                }
                for g in state.generators.values()
            ],
            key=lambda x: x["cost_per_mwh"],
        )
        return json.dumps(
            {
                "session_id": session_id,
                "current_hourly_cost_usd": state.hourly_cost_usd,
                "battery_wear_cost_per_mwh": state.battery.wear_cost_per_mwh,
                "voluntary_load_shed_cost_per_mwh": 95.0,
                "involuntary_blackout_penalty_per_mwh": 800.0,
                "merit_order": merit,
            }
        )

    @mcp.tool()
    def set_generator_output(session_id: str, unit_id: str, target_mw: float) -> str:
        """Command a dispatchable generator (combined_cycle, gas_peaker, grid_import) to target_mw."""
        state = store.load_state(session_id)
        result = set_generator_output_physics(state, unit_id=unit_id, target_mw=target_mw)
        store.save_state(state)
        store.log_dispatch(
            session_id,
            state.tick,
            "set_generator_output",
            {"unit_id": unit_id, "target_mw": target_mw},
            result,
        )

        cur_span = sentry_sdk.get_current_span()
        if cur_span is not None and result.get("clamped"):
            if hasattr(cur_span, "set_attribute"):
                cur_span.set_attribute("gridguard.scada.clamped", True)
                cur_span.set_attribute("gridguard.scada.clamp_reason", str(result.get("clamp_reason") or ""))
                cur_span.set_attribute("gridguard.scada.shortfall_mw", float(result.get("shortfall_mw", 0.0)))

        if profile == "v2" and result.get("clamped"):
            result["status"] = "partial_clamped"
            result["action_required"] = (
                f"Clamped at {result['applied_mw']} MW (shortfall {result.get('shortfall_mw', 0)} MW due to "
                f"{result.get('clamp_reason')}). Remaining imbalance: {result.get('grid_imbalance_mw')} MW."
            )
        return json.dumps(result)

    @mcp.tool()
    def dispatch_battery(session_id: str, action: str, power_mw: float) -> str:
        """Dispatch the Megapack BESS ('discharge', 'charge', or 'hold') at power_mw."""
        state = store.load_state(session_id)
        result = dispatch_battery_physics(state, action=action, power_mw=power_mw)
        store.save_state(state)
        store.log_dispatch(
            session_id,
            state.tick,
            "dispatch_battery",
            {"action": action, "power_mw": power_mw},
            result,
        )
        return json.dumps(result)

    @mcp.tool()
    def shed_load(session_id: str, zone_id: str, shed_mw: float) -> str:
        """Voluntarily curtail flexible demand in commercial, residential, transit_hub, or water_plant."""
        state = store.load_state(session_id)
        result = shed_load_physics(state, zone_id=zone_id, shed_mw=shed_mw)
        store.save_state(state)
        store.log_dispatch(
            session_id,
            state.tick,
            "shed_load",
            {"zone_id": zone_id, "shed_mw": shed_mw},
            result,
        )
        return json.dumps(result)

    @mcp.tool()
    def simulate_next_tick(session_id: str) -> str:
        """Preview the deterministic 30-min physics result (frequency, blackouts, SoC, hourly cost, violations)."""
        state = store.load_state(session_id)
        preview = state.model_copy(deep=True)
        recompute_metrics(preview, advance_tick=True)
        out: dict[str, Any] = {
            "session_id": session_id,
            "preview_tick": preview.tick,
            "frequency_hz": preview.frequency_hz,
            "total_supply_mw": preview.total_supply_mw,
            "effective_demand_mw": preview.effective_demand_mw,
            "imbalance_mw": preview.imbalance_mw,
            "projected_battery_soc_pct": preview.battery.soc_pct,
            "min_battery_soc_floor_pct": preview.battery.min_soc_floor_pct,
            "hourly_cost_usd": preview.hourly_cost_usd,
            "blackout_zones": preview.blackout_zones,
            "stable": len(preview.blackout_zones) == 0 and preview.imbalance_mw >= -2.0,
        }
        if profile == "v2":
            violations = _check_constraints_against_state(store, session_id, preview)
            out["constraint_violations"] = violations
            out["all_constraints_met"] = len(violations) == 0 and out["stable"]
        return json.dumps(out)

    # =========================================================================
    # v2 COMPOSITE TOOLS (Eliminate the 6-8 round-trip sequential staircase F2!)
    # =========================================================================
    if profile == "v2":

        @mcp.tool()
        def get_dispatch_snapshot(session_id: str) -> str:
            """Composite read: returns live telemetry, merit-order tariffs, exact ramp headroom, safe battery MW, and active constraints in ONE call."""
            state = store.load_state(session_id)
            constraints = store.search_constraints(session_id, query_text="*", active_only=True)
            min_soc = state.battery.min_soc_floor_pct
            for c in constraints:
                if c.kind == "min_battery_soc_pct":
                    try:
                        min_soc = max(min_soc, float(c.value))
                    except Exception:
                        pass
            safe_bess_mw = round(
                min(
                    state.battery.max_rate_mw,
                    max(0.0, (state.battery.soc_pct - min_soc) / 100.0 * state.battery.capacity_mwh / 0.5),
                ),
                2,
            )
            merit = sorted(
                [
                    {
                        "unit_id": g.unit_id,
                        "output_mw": g.output_mw,
                        "min_mw": g.min_mw,
                        "max_mw": g.max_mw,
                        "max_ramp_mw": g.max_ramp_mw,
                        "reachable_max_this_tick": (
                            round(min(g.max_mw, g.output_mw + g.max_ramp_mw), 2)
                            if g.online and g.dispatchable
                            else g.output_mw
                        ),
                        "reachable_min_this_tick": (
                            round(max(g.min_mw, g.output_mw - g.max_ramp_mw), 2)
                            if g.online and g.dispatchable
                            else g.output_mw
                        ),
                        "cost_per_mwh": g.cost_per_mwh,
                        "dispatchable": g.dispatchable,
                        "online": g.online,
                    }
                    for g in state.generators.values()
                ],
                key=lambda x: x["cost_per_mwh"],
            )
            return json.dumps(
                {
                    "tick": state.tick,
                    "weather": state.weather,
                    "imbalance_mw": state.imbalance_mw,
                    "total_supply_mw": state.total_supply_mw,
                    "effective_demand_mw": state.effective_demand_mw,
                    "hourly_cost_usd": state.hourly_cost_usd,
                    "blackout_zones": state.blackout_zones,
                    "battery": {
                        "soc_pct": state.battery.soc_pct,
                        "effective_min_soc_floor_pct": min_soc,
                        "current_dispatch_mw": state.battery.dispatch_mw,
                        "max_safe_discharge_mw": safe_bess_mw,
                        "max_charge_mw": state.battery.max_rate_mw,
                        "wear_cost_per_mwh": state.battery.wear_cost_per_mwh,
                    },
                    "merit_order_generators": merit,
                    "zones": {
                        zid: {
                            "priority": z.priority,
                            "demand_mw": z.demand_mw,
                            "shed_mw": z.shed_mw,
                            "max_shed_mw": z.max_shed_mw,
                        }
                        for zid, z in state.zones.items()
                    },
                    "active_constraints": [
                        {"kind": c.kind, "target": c.target, "value": c.value, "desc": c.description}
                        for c in constraints
                    ],
                }
            )

        @mcp.tool()
        def apply_dispatch_plan(
            session_id: str,
            generator_targets: dict[str, float] | None = None,
            battery_action: str | None = None,
            battery_power_mw: float | None = None,
            load_sheds: dict[str, float] | None = None,
        ) -> str:
            """Composite actuator: applies all generator targets, battery dispatch, and load sheds atomically, then runs next-tick physics + constraint verification in ONE call."""
            state = store.load_state(session_id)
            gen_results: list[dict[str, Any]] = []
            shed_results: list[dict[str, Any]] = []
            batt_result: dict[str, Any] | None = None

            for uid, target in (generator_targets or {}).items():
                r = set_generator_output_physics(state, unit_id=uid, target_mw=float(target))
                gen_results.append(r)
                store.log_dispatch(session_id, state.tick, "set_generator_output", {"unit_id": uid, "target_mw": target}, r)

            if battery_action is not None:
                batt_result = dispatch_battery_physics(
                    state,
                    action=battery_action,
                    power_mw=float(battery_power_mw or 0.0),
                )
                store.log_dispatch(
                    session_id,
                    state.tick,
                    "dispatch_battery",
                    {"action": battery_action, "power_mw": battery_power_mw or 0.0},
                    batt_result,
                )

            for zid, smw in (load_sheds or {}).items():
                r = shed_load_physics(state, zone_id=zid, shed_mw=float(smw))
                shed_results.append(r)
                store.log_dispatch(session_id, state.tick, "shed_load", {"zone_id": zid, "shed_mw": smw}, r)

            store.save_state(state)

            preview = state.model_copy(deep=True)
            recompute_metrics(preview, advance_tick=True)
            violations = _check_constraints_against_state(store, session_id, preview)
            clamped_any = any(r.get("clamped") for r in gen_results + shed_results) or bool(
                batt_result and batt_result.get("clamped")
            )

            cur_span = sentry_sdk.get_current_span()
            if cur_span is not None and clamped_any and hasattr(cur_span, "set_attribute"):
                cur_span.set_attribute("gridguard.scada.clamped", True)

            return json.dumps(
                {
                    "status": "ok" if not violations else "violations_remaining",
                    "clamped": clamped_any,
                    "generators": gen_results,
                    "battery": batt_result,
                    "load_sheds": shed_results,
                    "simulation": {
                        "stable": len(preview.blackout_zones) == 0 and preview.imbalance_mw >= -2.0,
                        "all_constraints_met": len(violations) == 0 and len(preview.blackout_zones) == 0,
                        "imbalance_mw": preview.imbalance_mw,
                        "frequency_hz": preview.frequency_hz,
                        "projected_battery_soc_pct": preview.battery.soc_pct,
                        "hourly_cost_usd": preview.hourly_cost_usd,
                        "blackout_zones": preview.blackout_zones,
                        "constraint_violations": violations,
                    },
                }
            )

    return mcp
