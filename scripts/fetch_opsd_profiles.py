"""Fetch real hourly grid telemetry (load, solar, wind, wholesale price) from Open Power System Data
(DOI: 10.25832/time_series/2020-10-06) using HTTP Range requests, and extract 40 real grid episodes:
  - 30 `eval` episodes from calendar year 2019 (DE_LU balancing zone)
  - 10 `holdout` episodes from calendar year 2020 (chronologically separated unseen year!)

Every episode records the exact UTC timestamp, raw DE_LU MW & EUR/MWh values, and deterministic
1/420 microgrid scaling factor so all benchmark numbers are 100% auditable.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

import httpx

OPSD_URL = "https://data.open-power-system-data.org/time_series/2020-10-06/time_series_60min_singleindex.csv"
OPSD_DOI = "https://doi.org/10.25832/time_series/2020-10-06"
SCALE_DIVISOR = 420.0  # Maps ~55,000 MW DE_LU grid cleanly to ~130 MW city microgrid

OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "opsd_real_grid_profiles.json"


def _f(val: str | None) -> float | None:
    if val is None or val.strip() == "":
        return None
    try:
        return float(val)
    except ValueError:
        return None


def main() -> None:
    headers = {"User-Agent": "GridGuard-Benchmark/2.0", "Accept-Encoding": "identity"}
    with httpx.Client(headers=headers, timeout=60.0, follow_redirects=True) as client:
        # 1. Fetch header line (first 16 KB) and inspect Content-Range for total size
        r_hdr = client.get(OPSD_URL, headers={"Range": "bytes=0-16384"})
        header_line = r_hdr.text.splitlines()[0]
        cols = next(csv.reader([header_line]))
        cr = r_hdr.headers.get("Content-Range", "")
        total_bytes = int(cr.split("/")[-1]) if "/" in cr else 0
        print(f"OPSD CSV size: {total_bytes:,} bytes | Columns: {len(cols)}")

        # Pick Germany/Luxembourg (DE_LU) columns
        ts_col = "utc_timestamp"
        load_col = "DE_LU_load_actual_entsoe_transparency"
        solar_col = "DE_LU_solar_generation_actual"
        wind_col = "DE_LU_wind_generation_actual"
        price_col = "DE_LU_price_day_ahead"
        for c in (ts_col, load_col, solar_col, wind_col, price_col):
            assert c in cols, f"Missing column {c}"

        # 2. Fetch last ~22 MB (covers full 2019 + 2020!)
        if total_bytes > 22_000_000:
            tail_start = total_bytes - 22_000_000
            r_tail = client.get(OPSD_URL, headers={"Range": f"bytes={tail_start}-{total_bytes - 1}"})
            lines = r_tail.text.splitlines()[1:]  # skip partial first line
        else:
            r_full = client.get(OPSD_URL, headers={"Accept-Encoding": "gzip"})
            lines = r_full.text.splitlines()[1:]

    reader = csv.DictReader(io.StringIO(header_line + "\n" + "\n".join(lines)))
    rows_2019: list[dict[str, Any]] = []
    rows_2020: list[dict[str, Any]] = []

    for r in reader:
        ts = r.get(ts_col, "")
        if not (ts.startswith("2019-") or ts.startswith("2020-")):
            continue
        load = _f(r.get(load_col))
        solar = _f(r.get(solar_col))
        wind = _f(r.get(wind_col))
        price = _f(r.get(price_col))
        if load is None or solar is None or wind is None or price is None:
            continue
        rec = {
            "utc_timestamp": ts,
            "raw_load_mw": round(load, 1),
            "raw_solar_mw": round(solar, 1),
            "raw_wind_mw": round(wind, 1),
            "raw_price_eur_mwh": round(price, 2),
        }
        if ts.startswith("2019-"):
            rows_2019.append(rec)
        else:
            rows_2020.append(rec)

    print(f"Parsed valid hourly rows: 2019={len(rows_2019)}, 2020={len(rows_2020)}")

    def build_episodes(rows: list[dict[str, Any]], year_label: str) -> dict[str, list[dict[str, Any]]]:
        """Find real consecutive 3-hour windows with distinct physical stress signatures."""
        candidates: list[dict[str, Any]] = []
        for i in range(len(rows) - 3):
            r0, r1, r2 = rows[i], rows[i + 1], rows[i + 2]
            solar_drop = r0["raw_solar_mw"] - r1["raw_solar_mw"]
            wind_drop = r0["raw_wind_mw"] - r1["raw_wind_mw"]
            ren0 = r0["raw_solar_mw"] + r0["raw_wind_mw"]
            ren1 = r1["raw_solar_mw"] + r1["raw_wind_mw"]
            ren_drop = ren0 - ren1
            candidates.append(
                {
                    "idx": i,
                    "utc_start": r0["utc_timestamp"],
                    "t0": r0,
                    "t1": r1,
                    "t2": r2,
                    "solar_drop": round(solar_drop, 1),
                    "wind_drop": round(wind_drop, 1),
                    "ren_drop": round(ren_drop, 1),
                    "peak_price": max(r0["raw_price_eur_mwh"], r1["raw_price_eur_mwh"], r2["raw_price_eur_mwh"]),
                    "min_price": min(r0["raw_price_eur_mwh"], r1["raw_price_eur_mwh"]),
                    "peak_load": max(r0["raw_load_mw"], r1["raw_load_mw"]),
                    "low_ren": min(ren0, ren1),
                }
            )

        used_days: set[str] = set()

        def pick(scored: list[dict[str, Any]], n: int, tag: str) -> list[dict[str, Any]]:
            picked: list[dict[str, Any]] = []
            for c in scored:
                day = c["utc_start"][:10]
                if day in used_days:
                    continue
                used_days.add(day)
                # Scale to ~130 MW city microgrid cleanly
                def scale_hour(h: dict[str, Any]) -> dict[str, Any]:
                    return {
                        "utc_timestamp": h["utc_timestamp"],
                        "raw_load_mw": h["raw_load_mw"],
                        "raw_solar_mw": h["raw_solar_mw"],
                        "raw_wind_mw": h["raw_wind_mw"],
                        "raw_price_eur_mwh": h["raw_price_eur_mwh"],
                        "city_demand_mw": round(max(95.0, min(175.0, h["raw_load_mw"] / SCALE_DIVISOR)), 1),
                        "city_solar_mw": round(max(0.0, min(55.0, h["raw_solar_mw"] / SCALE_DIVISOR)), 1),
                        "city_wind_mw": round(max(0.0, min(35.0, h["raw_wind_mw"] / SCALE_DIVISOR)), 1),
                        # Map real EUR/MWh day-ahead wholesale price to tie-line scarcity tariff ($/MWh)
                        "city_import_tariff_usd": round(max(15.0, h["raw_price_eur_mwh"] * 3.8), 1),
                    }

                picked.append(
                    {
                        "source_year": year_label,
                        "stress_tag": tag,
                        "utc_start": c["utc_start"],
                        "raw_solar_drop_mw": c["solar_drop"],
                        "raw_ren_drop_mw": c["ren_drop"],
                        "raw_peak_price_eur_mwh": c["peak_price"],
                        "hours": [scale_hour(c["t0"]), scale_hour(c["t1"]), scale_hour(c["t2"])],
                    }
                )
                if len(picked) >= n:
                    break
            return picked

        # 5 distinct real-world physical stress families
        ramp_traps = pick(sorted(candidates, key=lambda x: x["ren_drop"], reverse=True), 6 if year_label == "2019" else 2, "renewable_cliff")
        multi_turn = pick(sorted(candidates, key=lambda x: x["solar_drop"], reverse=True), 6 if year_label == "2019" else 2, "solar_collapse_multiturn")
        tariff_surge = pick(sorted(candidates, key=lambda x: x["peak_price"], reverse=True), 6 if year_label == "2019" else 2, "wholesale_price_spike")
        battery_tight = pick(sorted(candidates, key=lambda x: (x["peak_load"] - x["low_ren"]), reverse=True), 6 if year_label == "2019" else 2, "dunkelflaute_peak_net_load")
        edge_overrides = pick(sorted(candidates, key=lambda x: x["min_price"]), 6 if year_label == "2019" else 2, "negative_price_or_volatile_wind")

        return {
            "ramp_rate_trap": ramp_traps,
            "multi_turn_memory": multi_turn,
            "tariff_budget_squeeze": tariff_surge,
            "battery_cascade": battery_tight,
            "override_edge_cases": edge_overrides,
        }

    eval_2019 = build_episodes(rows_2019, "2019")
    holdout_2020 = build_episodes(rows_2020, "2020")

    payload = {
        "source": "Open Power System Data (OPSD) Time Series 2020-10-06",
        "doi": OPSD_DOI,
        "balancing_authority": "DE_LU (Germany / Luxembourg ENTSO-E Transparency)",
        "scale_divisor": SCALE_DIVISOR,
        "eval_year": 2019,
        "holdout_year": 2020,
        "eval_episodes": eval_2019,
        "holdout_episodes": holdout_2020,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    n_eval = sum(len(v) for v in eval_2019.values())
    n_hold = sum(len(v) for v in holdout_2020.values())
    print(f"Saved {n_eval} real 2019 eval episodes + {n_hold} real 2020 holdout episodes to {OUT_PATH}")
    # Print a few sample real timestamps!
    for cat, eps in eval_2019.items():
        e0 = eps[0]
        h0, h1 = e0["hours"][0], e0["hours"][1]
        print(f"  [2019 {cat}] {e0['utc_start']} | raw load={h0['raw_load_mw']}MW solar={h0['raw_solar_mw']}->{h1['raw_solar_mw']}MW price={h0['raw_price_eur_mwh']} EUR/MWh")
    for cat, eps in holdout_2020.items():
        e0 = eps[0]
        h0 = e0["hours"][0]
        print(f"  [2020 HOLDOUT {cat}] {e0['utc_start']} | raw load={h0['raw_load_mw']}MW solar={h0['raw_solar_mw']}MW wind={h0['raw_wind_mw']}MW price={h0['raw_price_eur_mwh']} EUR/MWh")


if __name__ == "__main__":
    main()
