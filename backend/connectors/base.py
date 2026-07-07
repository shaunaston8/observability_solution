"""Pluggable connector framework. All data enters RiskLens through a
registered connector - nothing is hardwired. Each connector pulls rows whose
loaded_at falls inside (last_sync, sim_time] from its source into the
analytics DB, validating batch headers against the data contract on the way."""
from datetime import datetime, timezone

from ..app import db


class SyncResult:
    def __init__(self):
        self.rows_ingested = 0
        self.batches: list[str] = []
        self.contract_violations: list[dict] = []

    def as_dict(self):
        return {"rows_ingested": self.rows_ingested, "batches": self.batches,
                "contract_violations": self.contract_violations}


class Connector:
    connector_type = "base"

    def __init__(self, row: dict):
        self.connector_id = row["connector_id"]
        self.name = row["name"]
        self.source = row["source"]
        self.target_domain = row["target_domain"]
        self.target_table = row["target_table"]
        self.schedule = row["schedule"]
        self.config = db.jload(row.get("config_json"), {}) or {}
        self.last_sync = row.get("last_sync") or "0000"

    def pull(self, since: str, until: str, result: SyncResult):
        raise NotImplementedError

    def sync(self, sim_time: str) -> SyncResult:
        result = SyncResult()
        try:
            self.pull(self.last_sync, sim_time, result)
            health = "degraded" if result.contract_violations else "healthy"
        except Exception as e:  # surface as sync health, never crash the replay
            result.contract_violations.append(
                {"dataset": self.target_table, "error": str(e), "kind": "sync_error"})
            health = "failed"
        self.last_sync = sim_time
        with db.tx() as conn:
            conn.execute(
                "UPDATE connectors SET last_sync=?, sync_health=? WHERE connector_id=?",
                (sim_time, health, self.connector_id))
        return result

    def insert_rows(self, table: str, columns: list[str], rows: list[tuple]) -> int:
        if not rows:
            return 0
        placeholders = ",".join("?" for _ in columns)
        collist = ",".join(columns)
        with db.tx() as conn:
            # INSERT OR REPLACE for PK'd masters; plain INSERT for append tables
            verb = "INSERT OR REPLACE" if self.config.get("upsert") else "INSERT"
            conn.executemany(
                f"{verb} INTO {table}({collist}) VALUES({placeholders})", rows)
        return len(rows)


def register_connector(connector_id: str, name: str, ctype: str, source: str,
                       target_domain: str, target_table: str, schedule: str,
                       config_extra: dict | None = None):
    with db.tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO connectors(connector_id,name,type,source,target_domain,"
            "target_table,schedule,last_sync,sync_health,config_json,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (connector_id, name, ctype, source, target_domain, target_table,
             schedule, None, "pending", db.jdump(config_extra or {}),
             datetime.now(timezone.utc).isoformat()))
