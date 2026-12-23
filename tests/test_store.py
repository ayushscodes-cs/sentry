"""SQLite GridStore persistence and constraint memory tests."""

from pathlib import Path
from gridguard.engine.models import ConstraintRecord
from gridguard.engine.store import GridStore


def test_store_roundtrip_and_telemetry_history(tmp_path: Path):
    store = GridStore(tmp_path / "test.db")
    state = store.init_session("sess_001", scenario_id="RMP-01")
    assert state.session_id == "sess_001"

    loaded = store.load_state("sess_001")
    assert loaded.total_demand_mw == state.total_demand_mw

    hist = store.get_telemetry_history("sess_001", zone_id="hospital", limit=24)
    assert len(hist) == 24
    assert hist[0]["zone_id"] == "hospital"


def test_constraint_memory_save_and_search(tmp_path: Path):
    store = GridStore(tmp_path / "test_mem.db")
    store.init_session("sess_mem")
    store.save_constraint(
        ConstraintRecord(
            constraint_id="c1",
            session_id="sess_mem",
            turn=1,
            kind="protect_zone",
            target="water_plant",
            value=True,
            description="Never shed Metro Water Treatment during storm",
        )
    )
    store.save_constraint(
        ConstraintRecord(
            constraint_id="c2",
            session_id="sess_mem",
            turn=1,
            kind="min_battery_soc_pct",
            target="battery_bank",
            value=25.0,
            description="Keep battery SoC above 25%",
        )
    )
    all_recs = store.search_constraints("sess_mem")
    assert len(all_recs) == 2

    water_recs = store.search_constraints("sess_mem", query_text="water treatment")
    assert len(water_recs) == 1
    assert water_recs[0].target == "water_plant"
