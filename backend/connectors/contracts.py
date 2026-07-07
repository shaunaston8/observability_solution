"""Data contract registry: versioned schemas stored in config/contracts/*.json
and mirrored into the contracts_registry table. The connector layer validates
every inbound batch header against the active contract - a mismatch surfaces
as a schema_drift contract violation."""
import json
from datetime import datetime, timezone
from pathlib import Path

from ..app import config, db


def sync_registry():
    """Load contract files into the registry table (idempotent)."""
    for path in sorted(config.CONTRACTS_DIR.glob("*.json")):
        with open(path, "r", encoding="utf-8") as fh:
            c = json.load(fh)
        with db.tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO contracts_registry(dataset,version,contract_json,created_at)"
                " VALUES(?,?,?,?)",
                (c["dataset"], c["version"], db.jdump(c),
                 datetime.now(timezone.utc).isoformat()))


def latest_contract(dataset: str) -> dict | None:
    row = db.q1(
        "SELECT contract_json FROM contracts_registry WHERE dataset=? "
        "ORDER BY version DESC LIMIT 1", (dataset,))
    return db.jload(row["contract_json"]) if row else None


def all_contracts() -> list[dict]:
    rows = db.q("SELECT contract_json FROM contracts_registry ORDER BY dataset, version")
    return [db.jload(r["contract_json"]) for r in rows]


def register_contract(contract: dict) -> dict:
    """Register a new contract (or new version) and persist it to disk."""
    existing = latest_contract(contract["dataset"])
    contract["version"] = (existing["version"] + 1) if existing else contract.get("version", 1)
    path = config.CONTRACTS_DIR / f"{contract['dataset']}_v{contract['version']}.json"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        json.dump(contract, fh, indent=2, sort_keys=True)
        fh.write("\n")
    with db.tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO contracts_registry(dataset,version,contract_json,created_at)"
            " VALUES(?,?,?,?)",
            (contract["dataset"], contract["version"], db.jdump(contract),
             datetime.now(timezone.utc).isoformat()))
    return contract


def validate_header(dataset: str, header: list[str]) -> dict:
    """Compare an inbound batch header with the active contract.
    Returns a diff usable for the old-vs-new contract violation view."""
    contract = latest_contract(dataset)
    if not contract:
        return {"ok": True, "missing": [], "unexpected": [], "contract_version": None}
    expected = [c["name"] for c in contract["columns"]]
    missing = [c for c in expected if c not in header]
    unexpected = [c for c in header if c not in expected]
    return {
        "ok": not missing and not unexpected,
        "missing": missing, "unexpected": unexpected,
        "expected_columns": expected, "received_columns": header,
        "contract_version": contract["version"],
    }
