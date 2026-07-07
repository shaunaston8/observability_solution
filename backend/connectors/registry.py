"""Connector registry: seeds the core connectors (all core datasets load
through the framework - none hardwired) and instantiates connectors by type."""
from ..app import config, db
from .base import Connector, register_connector
from .database_conn import DatabaseConnector
from .file_drop import FileDropConnector
from .rest_api import RestApiConnector

CONNECTOR_TYPES: dict[str, type[Connector]] = {
    "file_drop": FileDropConnector,
    "database": DatabaseConnector,
    "rest_api": RestApiConnector,
}

CORE_CONNECTORS = [
    dict(connector_id="conn-exposures-drop", name="Exposure Warehouse File Drop",
         ctype="file_drop", source=str(config.FILE_DROP_DIR),
         target_domain="Credit Exposures", target_table="exposures_daily",
         schedule="continuous watch",
         config_extra={"pattern": "exposures_*.csv"}),
    dict(connector_id="conn-creditmaster-obligors", name="CreditMaster API - Obligors",
         ctype="rest_api", source="http://localhost:8000/source-api/creditmaster/obligors",
         target_domain="Ratings", target_table="obligors",
         schedule="hourly poll",
         config_extra={"source_table": "obligors", "upsert": True}),
    dict(connector_id="conn-creditmaster-ratings", name="CreditMaster API - Ratings History",
         ctype="rest_api", source="http://localhost:8000/source-api/creditmaster/ratings_history",
         target_domain="Ratings", target_table="ratings_history",
         schedule="hourly poll",
         config_extra={"source_table": "ratings_history",
                       "canonical_tz": "UTC"}),
    dict(connector_id="conn-upstream-facilities", name="Loan System DB - Facilities",
         ctype="database", source=str(config.UPSTREAM_DB_PATH),
         target_domain="Credit Exposures", target_table="facilities",
         schedule="daily 05:30",
         config_extra={"source_table": "facilities", "upsert": True}),
    dict(connector_id="conn-upstream-collateral", name="Collateral System DB",
         ctype="database", source=str(config.UPSTREAM_DB_PATH),
         target_domain="Collateral", target_table="collateral",
         schedule="daily 05:30",
         config_extra={"source_table": "collateral", "upsert": True}),
    dict(connector_id="conn-upstream-gl", name="GL Reconciliation DB",
         ctype="database", source=str(config.UPSTREAM_DB_PATH),
         target_domain="Finance Reconciliation", target_table="gl_reconciliation",
         schedule="daily 05:00",
         config_extra={"source_table": "gl_reconciliation", "upsert": True}),
]


def seed_core_connectors():
    for c in CORE_CONNECTORS:
        register_connector(
            c["connector_id"], c["name"], c["ctype"], c["source"],
            c["target_domain"], c["target_table"], c["schedule"],
            c["config_extra"])


def load_connectors() -> list[Connector]:
    rows = db.q("SELECT * FROM connectors ORDER BY connector_id")
    out = []
    for r in rows:
        cls = CONNECTOR_TYPES.get(r["type"])
        if cls:
            out.append(cls(r))
    return out


def sync_all(sim_time: str) -> dict:
    """Sync every registered connector up to sim_time. Returns aggregate result."""
    total = {"rows_ingested": 0, "batches": [], "contract_violations": []}
    for c in load_connectors():
        res = c.sync(sim_time)
        total["rows_ingested"] += res.rows_ingested
        total["batches"] += res.batches
        for v in res.contract_violations:
            v["connector_id"] = c.connector_id
            total["contract_violations"].append(v)
    return total
