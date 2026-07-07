"""database connector: reads from a secondary SQLite file simulating an
upstream source database (e.g. the facilities/collateral/GL upstream)."""
import sqlite3

from .base import Connector, SyncResult
from . import contracts
from ..app import db


class DatabaseConnector(Connector):
    connector_type = "database"

    def pull(self, since: str, until: str, result: SyncResult):
        src_table = self.config.get("source_table", self.target_table)
        src = sqlite3.connect(self.source)
        src.row_factory = sqlite3.Row
        try:
            cur = src.execute(
                f"SELECT * FROM {src_table} WHERE loaded_at > ? AND loaded_at <= ?",
                (since, until))
            rows = cur.fetchall()
            if not rows:
                return
            header = rows[0].keys()
            check = contracts.validate_header(self.target_table, list(header))
            if not check["ok"]:
                result.contract_violations.append(
                    {"dataset": self.target_table, "batch_ref": src_table,
                     "kind": "contract_violation", **check})
                return
            result.rows_ingested += self.insert_rows(
                self.target_table, list(header), [tuple(r) for r in rows])
            result.batches.append(f"{src_table}@{until}")
        finally:
            src.close()
