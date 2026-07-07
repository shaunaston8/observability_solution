"""rest_api connector: polls a simulated source-system API (CreditMaster).
The API itself is served by this app under /source-api/creditmaster/* from
data/sources/creditmaster.db. The connector calls the same service layer the
HTTP endpoint uses (in-process transport), so replay ticks never depend on
the HTTP loop being free."""
import sqlite3

from ..app import config
from . import contracts
from .base import Connector, SyncResult


def source_api_query(table: str, since: str, until: str) -> dict:
    """Service layer for the simulated CreditMaster REST API."""
    if table not in ("obligors", "ratings_history"):
        raise ValueError(f"unknown CreditMaster table {table}")
    src = sqlite3.connect(config.CREDITMASTER_DB_PATH)
    src.row_factory = sqlite3.Row
    try:
        rows = src.execute(
            f"SELECT * FROM {table} WHERE loaded_at > ? AND loaded_at <= ?",
            (since, until)).fetchall()
        return {"table": table, "columns": (list(rows[0].keys()) if rows else []),
                "rows": [list(r) for r in rows]}
    finally:
        src.close()


class RestApiConnector(Connector):
    connector_type = "rest_api"

    def pull(self, since: str, until: str, result: SyncResult):
        table = self.config.get("source_table", self.target_table)
        payload = source_api_query(table, since, until)
        if not payload["rows"]:
            return
        check = contracts.validate_header(self.target_table, payload["columns"])
        if not check["ok"]:
            result.contract_violations.append(
                {"dataset": self.target_table, "batch_ref": f"{table}@{until}",
                 "kind": "contract_violation", **check})
            return
        result.rows_ingested += self.insert_rows(
            self.target_table, payload["columns"],
            [tuple(r) for r in payload["rows"]])
        result.batches.append(f"{table}@{until}")
