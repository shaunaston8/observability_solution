import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app import config, db  # noqa: E402
from backend.diagnosis import diagnose, worker  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def platform(tmp_path_factory):
    """Run the whole suite against an isolated DB + diagnosis cache, but the
    real (deterministic, seed-42) generated source data."""
    tmp = tmp_path_factory.mktemp("risklens")
    config.DB_PATH = tmp / "risklens.db"
    diagnose.CACHE_DB = tmp / "diagnosis_cache.db"
    db._conn = None
    worker.synchronous = True

    if not config.BREAK_MANIFEST_PATH.exists():
        from backend.generators.generate_data import generate
        generate()

    db.init_db()
    from backend.connectors import contracts, registry
    from backend.agent_telemetry import evals, ingest
    contracts.sync_registry()
    registry.seed_core_connectors()
    ingest.ensure_agents()
    evals.generate_golden_sets()
    db.state_set("sim_time", config.SIM_START)
    db.state_set("playing", "0")
    db.state_set("seconds_per_day", "5")
    yield
