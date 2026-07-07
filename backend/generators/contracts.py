"""Versioned data contracts for the core datasets (schema registry v1)."""
import json
from pathlib import Path


def _contract(dataset, columns, primary_key, freshness, domain):
    return {
        "dataset": dataset, "version": 1, "domain": domain,
        "columns": columns, "primary_key": primary_key,
        "freshness_expectation": freshness,
    }


def _col(name, ctype, nullable=False):
    return {"name": name, "type": ctype, "nullable": nullable}


CORE_CONTRACTS = [
    _contract("obligors", [
        _col("obligor_id", "string"), _col("name", "string"),
        _col("industry", "string"), _col("country", "string"),
        _col("internal_rating", "string"), _col("rating_date", "date"),
        _col("pd", "number"), _col("loaded_at", "datetime"),
    ], ["obligor_id"], "T+1 09:00", "Ratings"),
    _contract("facilities", [
        _col("facility_id", "string"), _col("obligor_id", "string"),
        _col("facility_type", "string"), _col("limit_amount", "number"),
        _col("currency", "string"), _col("origination_date", "date"),
        _col("maturity_date", "date"), _col("loaded_at", "datetime"),
    ], ["facility_id"], "T+1 09:00", "Credit Exposures"),
    _contract("exposures_daily", [
        _col("exposure_id", "string"), _col("facility_id", "string"),
        _col("snapshot_date", "date"), _col("drawn_amount", "number"),
        _col("undrawn_amount", "number"), _col("ead", "number"),
        _col("lgd", "number"), _col("rwa", "number"), _col("loaded_at", "datetime"),
    ], ["exposure_id"], "T+1 09:00", "Credit Exposures"),
    _contract("collateral", [
        _col("collateral_id", "string"), _col("facility_id", "string"),
        _col("collateral_type", "string"), _col("valuation_amount", "number", True),
        _col("valuation_date", "date"), _col("loaded_at", "datetime"),
    ], ["collateral_id"], "T+2 12:00", "Collateral"),
    _contract("ratings_history", [
        _col("obligor_id", "string"), _col("rating", "string"),
        _col("rating_date", "date"), _col("source_system", "string"),
        _col("loaded_at", "datetime"),
    ], ["obligor_id", "rating_date", "source_system"], "T+1 09:00", "Ratings"),
    _contract("gl_reconciliation", [
        _col("recon_id", "string"), _col("facility_id", "string"),
        _col("gl_balance", "number"), _col("risk_system_balance", "number"),
        _col("recon_date", "date"), _col("loaded_at", "datetime"),
    ], ["recon_id"], "T+1 12:00", "Finance Reconciliation"),
]


def write_core_contracts(contracts_dir: Path):
    contracts_dir.mkdir(parents=True, exist_ok=True)
    for c in CORE_CONTRACTS:
        path = contracts_dir / f"{c['dataset']}_v{c['version']}.json"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            json.dump(c, fh, indent=2, sort_keys=True)
            fh.write("\n")
