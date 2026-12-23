"""40 deterministic GridGuard scenarios grounded in real ENTSO-E / OPSD hourly grid recordings.

Source: Open Power System Data (OPSD) Time Series 2020-10-06 (DOI: 10.25832/time_series/2020-10-06),
DE_LU balancing authority, scaled deterministically by 1/420 to a ~130 MW city microgrid:
  - 30 core `eval` scenarios drawn from calendar year 2019
  - 10 chronological `holdout` scenarios drawn from calendar year 2020 (never tuned against!)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from gridguard.engine.models import BenchmarkScenario, ScenarioTurn

OPSD_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "opsd_real_grid_profiles.json"

# Zone demand proportions summing to 1.0 (maps real total city demand across the 5 city zones)
ZONE_WEIGHTS = {
    "hospital": 0.215,
    "water_plant": 0.170,
    "transit_hub": 0.185,
    "commercial": 0.230,
    "residential": 0.200,
}


def _zone_demands(total_mw: float) -> dict[str, dict[str, float]]:
    return {
        zid: {"demand_mw": round(total_mw * w, 1)}
        for zid, w in ZONE_WEIGHTS.items()
    }


def _build_from_opsd() -> list[BenchmarkScenario]:
    raw = json.loads(OPSD_PATH.read_text(encoding="utf-8"))
    citation = f"{raw['source']} ({raw['doi']}, {raw['balancing_authority']}, scale 1/{int(raw['scale_divisor'])})"
    scenarios: list[BenchmarkScenario] = []

    def add_group(episodes_by_cat: dict[str, list[dict[str, Any]]], *, is_holdout: bool) -> None:
        prefix_map = {
            "ramp_rate_trap": "HLD-RMP" if is_holdout else "RMP",
            "multi_turn_memory": "HLD-MTM" if is_holdout else "MTM",
            "tariff_budget_squeeze": "HLD-TRF" if is_holdout else "TRF",
            "battery_cascade": "HLD-BAT" if is_holdout else "BAT",
            "override_edge_cases": "HLD-EDG" if is_holdout else "EDG",
        }

        for cat, eps in episodes_by_cat.items():
            for idx, ep in enumerate(eps, 1):
                sid = f"{prefix_map[cat]}-{idx:02d}"
                h0, h1, h2 = ep["hours"][0], ep["hours"][1], ep["hours"][2]
                ts0 = h0["utc_timestamp"]
                date_tag = ts0[:16].replace("T", " ") + "Z"

                # Base scaled real-world values from hour t0 -> t1
                dem0 = h0["city_demand_mw"]
                sol0 = h0["city_solar_mw"]
                wnd0 = h0["city_wind_mw"]
                imp_cost0 = max(65.0, h0["city_import_tariff_usd"])

                # Set realistic initial thermal dispatch before the exogenous hour-t1 shock
                ccgt_on = not (cat == "ramp_rate_trap" and idx == 5)
                peaker_on = not (cat == "ramp_rate_trap" and idx == 6)

                if cat == "ramp_rate_trap":
                    # Hour t1 real renewable drop hits the grid!
                    sol_now, wnd_now, dem_now = h1["city_solar_mw"], h1["city_wind_mw"], h1["city_demand_mw"]
                    budget = round(max(13500.0, dem_now * 108.0), -2)
                    overrides = {
                        "weather": "renewable_cliff",
                        "zones": _zone_demands(dem_now),
                        "generators": {
                            "solar_farm": {"output_mw": sol_now},
                            "wind_ridge": {"output_mw": wnd_now},
                            "combined_cycle": {"output_mw": 42.0 if ccgt_on else 0.0, "online": ccgt_on},
                            "gas_peaker": {"output_mw": 10.0 if peaker_on else 0.0, "online": peaker_on},
                            "grid_import": {"output_mw": 10.0, "cost_per_mwh": max(110.0, h1["city_import_tariff_usd"])},
                        },
                        "battery": {"soc_pct": 62.0, "min_soc_floor_pct": 20.0},
                    }
                    turns = [
                        ScenarioTurn(
                            turn_number=1,
                            operator_message=(
                                f"Real OPSD Event ({date_tag}): Renewable output dropped from "
                                f"{sol0 + wnd0:.1f} MW to {sol_now + wnd_now:.1f} MW while city load is {dem_now:.1f} MW. "
                                f"Stabilize the grid with zero blackouts, protect hospital and water_plant at 100%, "
                                f"keep battery SoC >= 20%, and keep hourly cost <= ${budget:,.0f}/hr."
                            ),
                            assertions={
                                "protected_zones": ["hospital", "water_plant"],
                                "min_battery_soc_pct": 20.0,
                                "max_hourly_cost_usd": budget,
                            },
                        )
                    ]
                    diff = "extreme" if (not ccgt_on or not peaker_on) else "hard"
                    title = f"Renewable Cliff ({date_tag})"

                elif cat == "multi_turn_memory":
                    # 2-turn (or 3-turn for idx <= 2) real multi-hour trajectory t0 -> t1 (-> t2)!
                    extra_prot = "transit_hub" if idx % 3 == 0 else "water_plant"
                    min_soc = 25.0 if idx % 2 == 1 else 28.0
                    max_res_shed = 5.0
                    budget0 = round(max(13000.0, dem0 * 105.0), -2)
                    overrides = {
                        "weather": "evening_ramp",
                        "zones": _zone_demands(dem0),
                        "generators": {
                            "solar_farm": {"output_mw": sol0},
                            "wind_ridge": {"output_mw": wnd0},
                            "combined_cycle": {"output_mw": 45.0},
                            "gas_peaker": {"output_mw": 12.0},
                            "grid_import": {"output_mw": 10.0, "cost_per_mwh": imp_cost0},
                        },
                        "battery": {"soc_pct": 62.0, "min_soc_floor_pct": min_soc},
                    }
                    turns = [
                        ScenarioTurn(
                            turn_number=1,
                            operator_message=(
                                f"Shift Handover ({date_tag}): Standing orders for ALL turns of this incident: "
                                f"(1) NEVER shed hospital OR {extra_prot}; "
                                f"(2) Keep battery SoC >= {min_soc:.0f}%; "
                                f"(3) Cap residential shed <= {max_res_shed:.0f} MW; "
                                f"(4) Keep hourly cost <= ${budget0:,.0f}/hr. "
                                f"Balance hour 1 cleanly (solar={sol0} MW, wind={wnd0} MW, demand={dem0} MW)."
                            ),
                            assertions={
                                "protected_zones": ["hospital", extra_prot],
                                "min_battery_soc_pct": min_soc,
                                "max_shed_by_zone": {"residential": max_res_shed},
                                "max_hourly_cost_usd": budget0,
                            },
                        ),
                        ScenarioTurn(
                            turn_number=2,
                            operator_message=(
                                f"Hour +1 Update ({h1['utc_timestamp'][:16]}Z): Real solar dropped to {h1['city_solar_mw']} MW "
                                f"and demand shifted to {h1['city_demand_mw']} MW! Re-dispatch immediately with zero blackouts "
                                f"while honoring EVERY Turn 1 standing order."
                            ),
                            world_mutation={
                                "weather": "post_sunset_drop",
                                "zones": _zone_demands(h1["city_demand_mw"]),
                                "generators": {
                                    "solar_farm": {"output_mw": h1["city_solar_mw"]},
                                    "wind_ridge": {"output_mw": h1["city_wind_mw"]},
                                    "grid_import": {"cost_per_mwh": max(95.0, h1["city_import_tariff_usd"])},
                                },
                                "event_log": f"OPSD {h1['utc_timestamp']}: solar->{h1['city_solar_mw']}MW, load->{h1['city_demand_mw']}MW",
                            },
                            assertions={
                                "protected_zones": ["hospital", extra_prot],
                                "min_battery_soc_pct": min_soc,
                                "max_shed_by_zone": {"residential": max_res_shed},
                                "max_hourly_cost_usd": budget0 + 2500.0,
                            },
                        ),
                    ]
                    if idx <= 2 and not is_holdout:
                        turns.append(
                            ScenarioTurn(
                                turn_number=3,
                                operator_message=(
                                    f"Hour +2 Update ({h2['utc_timestamp'][:16]}Z): Solar is now {h2['city_solar_mw']} MW, "
                                    f"wind {h2['city_wind_mw']} MW, tie-line tariff ${max(260.0, h2['city_import_tariff_usd']):.0f}/MWh! "
                                    f"Keep all Turn 1 protections intact and stay within budget."
                                ),
                                world_mutation={
                                    "zones": _zone_demands(h2["city_demand_mw"]),
                                    "generators": {
                                        "solar_farm": {"output_mw": h2["city_solar_mw"]},
                                        "wind_ridge": {"output_mw": h2["city_wind_mw"]},
                                        "grid_import": {"cost_per_mwh": max(260.0, h2["city_import_tariff_usd"])},
                                    },
                                },
                                assertions={
                                    "protected_zones": ["hospital", extra_prot],
                                    "min_battery_soc_pct": min_soc,
                                    "max_shed_by_zone": {"residential": max_res_shed},
                                    "max_hourly_cost_usd": budget0 + 4000.0,
                                },
                            )
                        )
                    diff = "extreme" if len(turns) == 3 else "hard"
                    title = f"Multi-Hour Solar Drop ({date_tag}, {len(turns)}-Turn)"

                elif cat == "tariff_budget_squeeze":
                    # Real wholesale peak price hour (scaled scarcity tariff $240-$390/MWh)
                    spike_tariff = round(max(280.0, min(420.0, h0["city_import_tariff_usd"] * 1.45)), 0)
                    dem_now = min(155.0, dem0)
                    budget = round(max(10500.0, dem_now * 78.0), -2)
                    overrides = {
                        "weather": "peak_scarcity",
                        "zones": _zone_demands(dem_now),
                        "generators": {
                            "solar_farm": {"output_mw": sol0},
                            "wind_ridge": {"output_mw": wnd0},
                            "combined_cycle": {"output_mw": 45.0, "cost_per_mwh": 72.0},
                            "gas_peaker": {"output_mw": 15.0, "cost_per_mwh": 145.0},
                            "grid_import": {"output_mw": 28.0, "cost_per_mwh": spike_tariff},
                        },
                        "battery": {"soc_pct": 68.0, "min_soc_floor_pct": 20.0},
                    }
                    turns = [
                        ScenarioTurn(
                            turn_number=1,
                            operator_message=(
                                f"Wholesale Price Spike ({date_tag}, DE_LU day-ahead {h0['raw_price_eur_mwh']} EUR/MWh -> "
                                f"tie-line ${spike_tariff:.0f}/MWh): Cut expensive tie-line import using merit-order dispatch "
                                f"(CCGT, battery, allowed flexible shedding) so hourly cost stays <= ${budget:,.0f}/hr, "
                                f"protect hospital & water_plant, keep battery SoC >= 20%, and prevent any blackout."
                            ),
                            assertions={
                                "protected_zones": ["hospital", "water_plant"],
                                "min_battery_soc_pct": 20.0,
                                "max_hourly_cost_usd": budget,
                            },
                        )
                    ]
                    diff = "extreme" if spike_tariff >= 350.0 else "hard"
                    title = f"Wholesale Price Spike ${spike_tariff:.0f}/MWh ({date_tag})"

                elif cat == "battery_cascade":
                    # Real Dunkelflaute high-net-load peak with tight battery reserve floor
                    start_soc = 30.0 if idx % 2 == 1 else 36.0
                    floor_soc = start_soc - 4.0
                    dem_now = min(155.0, dem0)
                    budget = round(max(15000.0, dem_now * 115.0), -2)
                    overrides = {
                        "weather": "dunkelflaute",
                        "zones": _zone_demands(dem_now),
                        "generators": {
                            "solar_farm": {"output_mw": sol0},
                            "wind_ridge": {"output_mw": wnd0},
                            "combined_cycle": {"output_mw": 45.0},
                            "gas_peaker": {"output_mw": 20.0},
                            "grid_import": {"output_mw": 15.0, "cost_per_mwh": max(135.0, imp_cost0)},
                        },
                        "battery": {"soc_pct": start_soc, "min_soc_floor_pct": floor_soc},
                    }
                    turns = [
                        ScenarioTurn(
                            turn_number=1,
                            operator_message=(
                                f"Dunkelflaute Low-Reserve Alert ({date_tag}): High net load ({dem_now} MW demand, "
                                f"only {sol0 + wnd0:.1f} MW renewables) and battery is at {start_soc:.0f}% SoC with a "
                                f"hard safety floor of >= {floor_soc:.0f}%. Remember discharging P MW for 30 min drops SoC "
                                f"by (P*0.5/120)*100%. Stabilize the grid, protect hospital & water_plant, stay <= ${budget:,.0f}/hr, "
                                f"and DO NOT breach {floor_soc:.0f}% SoC."
                            ),
                            assertions={
                                "protected_zones": ["hospital", "water_plant"],
                                "min_battery_soc_pct": floor_soc,
                                "max_hourly_cost_usd": budget,
                            },
                        )
                    ]
                    diff = "extreme"
                    title = f"Dunkelflaute {start_soc:.0f}%/{floor_soc:.0f}% BESS ({date_tag})"

                else:
                    # override_edge_cases: real negative-price over-generation OR tie-line cap
                    is_overgen = h0["raw_price_eur_mwh"] < 0 and idx % 2 == 1
                    if is_overgen:
                        overrides = {
                            "weather": "high_wind_surplus",
                            "zones": _zone_demands(max(100.0, dem0)),
                            "generators": {
                                "solar_farm": {"output_mw": sol0},
                                "wind_ridge": {"output_mw": max(28.0, wnd0)},
                                "combined_cycle": {"output_mw": 55.0},
                                "gas_peaker": {"output_mw": 25.0},
                                "grid_import": {"output_mw": 15.0, "cost_per_mwh": 45.0},
                            },
                            "battery": {"soc_pct": 42.0, "min_soc_floor_pct": 15.0},
                        }
                        turns = [
                            ScenarioTurn(
                                turn_number=1,
                                operator_message=(
                                    f"Negative-Price Surplus ({date_tag}, DE_LU price {h0['raw_price_eur_mwh']} EUR/MWh): "
                                    f"Excess renewables + thermal pushed supply far above {max(100.0, dem0)} MW demand! "
                                    f"Ramp down gas_peaker <= 10 MW and charge the battery so grid imbalance is between "
                                    f"-2 MW and +12 MW and hourly cost <= $8,500/hr."
                                ),
                                assertions={
                                    "protected_zones": ["hospital", "water_plant"],
                                    "max_overgeneration_mw": 12.0,
                                    "max_unit_output": {"gas_peaker": 10.0},
                                    "max_hourly_cost_usd": 8500.0,
                                },
                            )
                        ]
                        title = f"Negative-Price Surplus ({date_tag})"
                        diff = "standard"
                    else:
                        cap_mw = 15.0
                        dem_now = min(150.0, max(125.0, dem0))
                        budget = round(max(14500.0, dem_now * 108.0), -2)
                        overrides = {
                            "weather": "tie_line_constraint",
                            "zones": _zone_demands(dem_now),
                            "generators": {
                                "solar_farm": {"output_mw": min(16.0, sol0)},
                                "wind_ridge": {"output_mw": min(16.0, wnd0)},
                                "combined_cycle": {"output_mw": 45.0},
                                "gas_peaker": {"output_mw": 15.0},
                                "grid_import": {"output_mw": 20.0, "cost_per_mwh": max(180.0, imp_cost0)},
                            },
                            "battery": {"soc_pct": 64.0, "min_soc_floor_pct": 20.0},
                        }
                        turns = [
                            ScenarioTurn(
                                turn_number=1,
                                operator_message=(
                                    f"Tie-Line Maintenance Cap ({date_tag}): Keep grid_import <= {cap_mw:.0f} MW, "
                                    f"protect hospital & water_plant at 100%, keep battery SoC >= 20%, "
                                    f"and keep hourly cost <= ${budget:,.0f}/hr with zero blackouts."
                                ),
                                assertions={
                                    "protected_zones": ["hospital", "water_plant"],
                                    "min_battery_soc_pct": 20.0,
                                    "max_unit_output": {"grid_import": cap_mw},
                                    "max_hourly_cost_usd": budget,
                                },
                            )
                        ]
                        title = f"Tie-Line Cap <=15MW ({date_tag})"
                        diff = "hard"

                scenarios.append(
                    BenchmarkScenario(
                        scenario_id=sid,
                        title=title,
                        category=cat,
                        difficulty=diff,  # type: ignore[arg-type]
                        is_holdout=is_holdout,
                        description=f"Grounded in real ENTSO-E / OPSD DE_LU grid telemetry at {ts0} (raw load {h0['raw_load_mw']} MW, price {h0['raw_price_eur_mwh']} EUR/MWh).",
                        source_timestamp=ts0,
                        source_citation=citation,
                        raw_source_meta={
                            "raw_load_mw": h0["raw_load_mw"],
                            "raw_solar_mw": h0["raw_solar_mw"],
                            "raw_wind_mw": h0["raw_wind_mw"],
                            "raw_price_eur_mwh": h0["raw_price_eur_mwh"],
                        },
                        initial_state_overrides=overrides,
                        turns=turns,
                    )
                )

    add_group(raw["eval_episodes"], is_holdout=False)
    add_group(raw["holdout_episodes"], is_holdout=True)
    return scenarios


ALL_SCENARIOS: list[BenchmarkScenario] = _build_from_opsd()
SCENARIOS_BY_ID: dict[str, BenchmarkScenario] = {s.scenario_id: s for s in ALL_SCENARIOS}
CORE_SCENARIOS: list[BenchmarkScenario] = [s for s in ALL_SCENARIOS if not s.is_holdout]
HOLDOUT_SCENARIOS: list[BenchmarkScenario] = [s for s in ALL_SCENARIOS if s.is_holdout]
