"""file_drop connector: watches a folder for CSV batches. Every file header is
validated against the dataset's data contract before ingest; a mismatch stages
the batch and raises a contract violation instead of loading bad data."""
import csv
import re
from datetime import date, timedelta
from pathlib import Path

from ..app import db
from . import contracts
from .base import Connector, SyncResult


def _freshness_deadline(bd: str, expectation: str) -> str | None:
    """Parse 'T+1 09:00' style expectations into a deadline for a business date."""
    m = re.match(r"T\+(\d+)\s+(\d{2}):(\d{2})", expectation or "")
    if not m:
        return None
    d = date.fromisoformat(bd) + timedelta(days=int(m.group(1)))
    return f"{d.isoformat()}T{m.group(2)}:{m.group(3)}:00"


class FileDropConnector(Connector):
    connector_type = "file_drop"

    def _staged(self, fname: str) -> bool:
        return bool(db.q1(
            "SELECT id FROM staged_batches WHERE connector_id=? AND batch_ref=? AND ingested=0",
            (self.connector_id, fname)))

    def pull(self, since: str, until: str, result: SyncResult):
        folder = Path(self.source)
        pattern = self.config.get("pattern", "*.csv")
        dataset = self.target_table
        for path in sorted(folder.glob(pattern)):
            if self._staged(path.name):
                continue
            with open(path, "r", newline="", encoding="utf-8") as fh:
                reader = csv.reader(fh)
                header = next(reader)
                # cheap peek: batches carry a uniform loaded_at, so the first
                # data row tells us whether this file is in the sync window
                first = next(reader, None)
                if first is not None and "loaded_at" in header:
                    first_loaded = first[header.index("loaded_at")]
                    if first_loaded <= since or first_loaded > until:
                        continue
                check = contracts.validate_header(dataset, header)
                if not check["ok"]:
                    with db.tx() as conn:
                        conn.execute(
                            "INSERT INTO staged_batches(connector_id,batch_ref,reason,header_json,created_at)"
                            " VALUES(?,?,?,?,?)",
                            (self.connector_id, path.name, "contract_violation",
                             db.jdump(check), until))
                    result.contract_violations.append(
                        {"dataset": dataset, "batch_ref": path.name,
                         "kind": "contract_violation", **check})
                    continue
                # Late batches (arrived past the contract freshness deadline)
                # are staged for controlled backfill rather than auto-loaded:
                # the remediation engine ingests them via backfill_late_feed.
                if first is not None and "snapshot_date" in header:
                    contract = contracts.latest_contract(dataset) or {}
                    deadline = _freshness_deadline(
                        first[header.index("snapshot_date")],
                        contract.get("freshness_expectation", ""))
                    if deadline and first[header.index("loaded_at")] > deadline:
                        with db.tx() as conn:
                            conn.execute(
                                "INSERT INTO staged_batches(connector_id,batch_ref,reason,header_json,created_at)"
                                " VALUES(?,?,?,?,?)",
                                (self.connector_id, path.name, "late_arrival",
                                 db.jdump({"deadline": deadline}), until))
                        continue
                loaded_idx = header.index("loaded_at")
                data_iter = [first] if first is not None else []
                rows = [tuple(r) for r in (*data_iter, *reader)
                        if since < r[loaded_idx] <= until]
            if rows:
                result.rows_ingested += self.insert_rows(dataset, header, rows)
                result.batches.append(path.name)

    @staticmethod
    def ingest_with_mapping(connector_id: str, batch_ref: str, mapping: dict) -> int:
        """Used by the remap_schema_field remediation executor: ingest a staged
        batch after renaming columns per `mapping` (e.g. drawn_amt->drawn_amount)."""
        conn_row = db.q1("SELECT * FROM connectors WHERE connector_id=?", (connector_id,))
        c = FileDropConnector(conn_row)
        path = Path(c.source) / batch_ref
        with open(path, "r", newline="", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            header = [mapping.get(col, col) for col in next(reader)]
            rows = [tuple(r) for r in reader]
        n = c.insert_rows(c.target_table, header, rows)
        with db.tx() as dbc:
            dbc.execute(
                "UPDATE staged_batches SET ingested=1 WHERE connector_id=? AND batch_ref=?",
                (connector_id, batch_ref))
        return n
