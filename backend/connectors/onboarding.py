"""Add Dataset onboarding wizard: schema inference -> domain mapping ->
auto-provisioned baseline health checks + proposed data contract.
Demo moment: onboard limits_covenants live and watch monitoring appear with
zero manual rule-writing."""
import csv
import re
from datetime import datetime, timezone
from pathlib import Path

from ..app import db
from . import contracts
from .base import register_connector

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
_INT_RE = re.compile(r"^-?\d+$")


def _infer_type(values: list[str]) -> str:
    vals = [v for v in values if v not in ("", None)]
    if not vals:
        return "string"
    if all(_DATETIME_RE.match(v) for v in vals):
        return "datetime"
    if all(_DATE_RE.match(v) for v in vals):
        return "date"
    if all(_INT_RE.match(v) for v in vals):
        return "integer"
    if all(_NUM_RE.match(v) for v in vals):
        return "number"
    return "string"


def infer_schema(file_path: str, sample_limit: int = 2000) -> dict:
    """Infer types, null profile, candidate keys and candidate FKs from a CSV."""
    path = Path(file_path)
    with open(path, "r", newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        sample = []
        total = 0
        for row in reader:
            total += 1
            if len(sample) < sample_limit:
                sample.append(row)
    cols = []
    known_pks = {"facilities": "facility_id", "obligors": "obligor_id",
                 "collateral": "collateral_id"}
    for i, name in enumerate(header):
        values = [r[i] for r in sample if i < len(r)]
        nonnull = [v for v in values if v not in ("", None)]
        distinct = len(set(nonnull))
        col = {
            "name": name,
            "type": _infer_type(values),
            "null_rate": round(1 - (len(nonnull) / max(1, len(values))), 4),
            "distinct_ratio": round(distinct / max(1, len(values)), 4),
            "candidate_key": distinct == len(values) and len(nonnull) == len(values),
            "candidate_fk": None,
        }
        # candidate FK: *_id column whose sampled values exist in a known master
        for table, pk in known_pks.items():
            if name == pk and not col["candidate_key"]:
                hits = db.scalar(
                    f"SELECT COUNT(*) FROM {table} WHERE {pk} IN ({','.join('?' for _ in nonnull[:50])})",
                    tuple(nonnull[:50]))
                if hits and hits > 0:
                    col["candidate_fk"] = f"{table}.{pk}"
        cols.append(col)
    return {"file": str(path), "row_count": total, "columns": cols,
            "sample_rows": [dict(zip(header, r)) for r in sample[:5]],
            "proposed_primary_key": [c["name"] for c in cols if c["candidate_key"]][:1]}


def propose_contract(dataset: str, domain: str, inferred: dict) -> dict:
    return {
        "dataset": dataset, "version": 1, "domain": domain,
        "columns": [{"name": c["name"], "type": c["type"],
                     "nullable": c["null_rate"] > 0} for c in inferred["columns"]],
        "primary_key": inferred["proposed_primary_key"],
        "freshness_expectation": "T+1 09:00",
    }


def provision_dataset(dataset: str, domain: str, file_path: str,
                      inferred: dict, sim_time: str) -> dict:
    """Complete onboarding: create table, register contract + connector,
    auto-provision baseline health checks, ingest the initial batch."""
    contract = contracts.register_contract(propose_contract(dataset, domain, inferred))

    # create analytics table from the inferred schema
    typemap = {"integer": "INTEGER", "number": "REAL", "date": "TEXT",
               "datetime": "TEXT", "string": "TEXT"}
    safe = lambda n: re.sub(r"[^A-Za-z0-9_]", "_", n)
    coldefs = ", ".join(f"{safe(c['name'])} {typemap[c['type']]}"
                        for c in inferred["columns"])
    with db.tx() as conn:
        conn.execute(f"CREATE TABLE IF NOT EXISTS {safe(dataset)}({coldefs})")

    connector_id = f"conn-onboarded-{safe(dataset)}"
    register_connector(connector_id, f"Onboarded: {dataset}", "file_drop",
                       str(Path(file_path).parent), domain, safe(dataset),
                       "continuous watch",
                       {"pattern": Path(file_path).name})

    # baseline health checks auto-provision: completeness, freshness, uniqueness
    now = datetime.now(timezone.utc).isoformat()
    checks = [
        ("completeness", {"columns": [c["name"] for c in inferred["columns"]
                                      if c["null_rate"] == 0], "max_null_rate": 0.01}),
        ("freshness", {"max_age_hours": 36}),
        ("uniqueness", {"key": contract["primary_key"]}),
    ]
    with db.tx() as conn:
        for check_type, params in checks:
            conn.execute(
                "INSERT INTO provisioned_checks(dataset,check_type,params_json,created_at)"
                " VALUES(?,?,?,?)", (safe(dataset), check_type, db.jdump(params), now))

    # initial ingest (onboarding loads the whole file regardless of loaded_at)
    with open(file_path, "r", newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = [safe(h) for h in next(reader)]
        rows = [tuple(r) for r in reader]
    with db.tx() as conn:
        conn.executemany(
            f"INSERT INTO {safe(dataset)}({','.join(header)}) "
            f"VALUES({','.join('?' for _ in header)})", rows)
    with db.tx() as conn:
        conn.execute("UPDATE connectors SET last_sync=?, sync_health='healthy' WHERE connector_id=?",
                     (sim_time, connector_id))
    return {"dataset": dataset, "contract": contract, "connector_id": connector_id,
            "checks": [c[0] for c in checks], "rows_ingested": len(rows)}
