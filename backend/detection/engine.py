"""Detection engine. Runs configured rules against the analytics DB, raises
fingerprint-deduped exceptions into the unified feed, and re-runs the
originating rule for post-remediation verification."""
import uuid

from ..app import config, db
from ..generators.generate_data import PD_MAP, k_factor
from ..workflow import chain_log, state_machine

SEV_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def _rules() -> list[dict]:
    return config.load_detection_config()["rules"]


def _rule(rule_id: str) -> dict:
    return next(r for r in _rules() if r["rule_id"] == rule_id)


# ---------------------------------------------------------------- checkers

def check_freshness_exposures(rule, sim_time):
    out = []
    p = rule["params"]
    for bd in config.BUSINESS_DATES:
        day = int(bd[-2:])
        deadline = f"2026-06-{day + p['deadline_lag_days']:02d}T{p['deadline_hour']:02d}:00:00"
        if sim_time < deadline:
            continue
        n = db.scalar("SELECT COUNT(*) FROM exposures_daily WHERE snapshot_date=?", (bd,))
        if not n:
            out.append({
                "fingerprint": f"late_feed|exposures_daily|{bd}",
                "title": f"Exposures feed for {bd} missed T+1 09:00 deadline",
                "detail": {"table": "exposures_daily", "business_date": bd,
                           "deadline": deadline, "records": [f"exposures_{bd.replace('-','')}.csv"],
                           "financial_amount": 0, "feeds_regulatory_report": False},
            })
    return out


def check_orphaned_exposures(rule, sim_time):
    rows = db.q(
        "SELECT e.snapshot_date, e.exposure_id, e.facility_id, e.ead FROM exposures_daily e "
        "LEFT JOIN facilities f ON e.facility_id=f.facility_id WHERE f.facility_id IS NULL")
    by_date: dict[str, list] = {}
    for r in rows:
        by_date.setdefault(r["snapshot_date"], []).append(r)
    out = []
    for bd, recs in sorted(by_date.items()):
        out.append({
            "fingerprint": f"orphaned_exposure|{bd}",
            "title": f"{len(recs)} exposure rows reference facilities missing from the master ({bd})",
            "detail": {"table": "exposures_daily", "business_date": bd,
                       "records": sorted(r["exposure_id"] for r in recs),
                       "orphan_facilities": sorted({r["facility_id"] for r in recs}),
                       "financial_amount": round(sum(r["ead"] for r in recs), 2),
                       "feeds_regulatory_report": False},
        })
    return out


def rwa_impact_for_obligor(obligor_id: str, old_rating: str, new_rating: str) -> float:
    rows = db.q(
        "SELECT e.ead, e.lgd FROM exposures_daily e "
        "JOIN facilities f ON e.facility_id=f.facility_id "
        "WHERE f.obligor_id=? AND e.snapshot_date="
        "(SELECT MAX(snapshot_date) FROM exposures_daily WHERE facility_id IN "
        " (SELECT facility_id FROM facilities WHERE obligor_id=?))",
        (obligor_id, obligor_id))
    delta_k = k_factor(PD_MAP[new_rating]) - k_factor(PD_MAP[old_rating])
    return round(sum(r["ead"] * r["lgd"] for r in rows) * delta_k, 2)


def check_rating_staleness(rule, sim_time):
    rows = db.q("""
        SELECT o.obligor_id, o.name, o.internal_rating AS master_rating,
               o.rating_date AS master_date, h.rating AS latest_rating,
               h.rating_date AS latest_date, h.source_system
        FROM obligors o
        JOIN (SELECT obligor_id, rating, rating_date, source_system,
                     ROW_NUMBER() OVER (PARTITION BY obligor_id ORDER BY rating_date DESC) rn
              FROM ratings_history) h
          ON h.obligor_id = o.obligor_id AND h.rn = 1
        WHERE h.rating != o.internal_rating AND h.rating_date > o.rating_date""")
    out = []
    for r in rows:
        if r["latest_rating"] not in PD_MAP or r["master_rating"] not in PD_MAP:
            continue
        impact = rwa_impact_for_obligor(r["obligor_id"], r["master_rating"], r["latest_rating"])
        if abs(impact) < rule["params"]["min_rwa_impact"]:
            continue
        out.append({
            "fingerprint": f"rating_staleness|{r['obligor_id']}",
            "title": f"Stale rating feeding RWA: {r['name']} is {r['latest_rating']} "
                     f"({r['source_system']}, {r['latest_date']}) but master carries {r['master_rating']}",
            "detail": {"table": "obligors", "records": [r["obligor_id"]],
                       "obligor_id": r["obligor_id"], "obligor_name": r["name"],
                       "master_rating": r["master_rating"], "master_date": r["master_date"],
                       "latest_rating": r["latest_rating"], "latest_date": r["latest_date"],
                       "source_system": r["source_system"],
                       "rwa_impact": impact, "financial_amount": abs(impact),
                       "feeds_regulatory_report": True,
                       "business_date": r["latest_date"]},
        })
    return out


def check_collateral_valuation_gap(rule, sim_time):
    sim_date = sim_time[:10]
    rows = db.q(
        "SELECT collateral_id, facility_id, valuation_date, valuation_amount, loaded_at "
        "FROM collateral WHERE valuation_amount IS NULL "
        "OR julianday(?) - julianday(valuation_date) > ?",
        (sim_date, rule["params"]["max_age_days"]))
    by_batch: dict[str, list] = {}
    for r in rows:
        by_batch.setdefault(r["loaded_at"], []).append(r)
    out = []
    for batch, recs in sorted(by_batch.items()):
        missing = sum(1 for r in recs if r["valuation_amount"] is None)
        out.append({
            "fingerprint": f"collateral_valuation_gap|{batch}",
            "title": f"{len(recs)} collateral valuations stale or missing (batch {batch[:10]})",
            "detail": {"table": "collateral", "records": sorted(r["collateral_id"] for r in recs),
                       "facilities": sorted({r["facility_id"] for r in recs}),
                       "missing_amounts": missing, "business_date": batch[:10],
                       "financial_amount": round(sum(r["valuation_amount"] or 0 for r in recs), 2),
                       "feeds_regulatory_report": False},
        })
    return out


def check_gl_recon_break(rule, sim_time):
    tol = rule["params"]["tolerance"]
    materiality = config.load_gating_config().get("gl_materiality_threshold", 250000)
    rows = db.q(
        "SELECT recon_id, facility_id, recon_date, gl_balance, risk_system_balance, "
        "ABS(gl_balance - risk_system_balance) AS diff FROM gl_reconciliation "
        "WHERE ABS(gl_balance - risk_system_balance) > ?", (tol,))
    by_date: dict[str, list] = {}
    for r in rows:
        by_date.setdefault(r["recon_date"], []).append(r)
    out = []
    for bd, recs in sorted(by_date.items()):
        max_diff = max(r["diff"] for r in recs)
        total = round(sum(r["diff"] for r in recs), 2)
        above = max_diff > materiality
        out.append({
            "fingerprint": f"gl_recon_break|{bd}",
            "title": f"{len(recs)} GL vs risk-system reconciliation break(s) on {bd} "
                     f"(total {total:,.0f}{', ABOVE materiality' if above else ''})",
            "detail": {"table": "gl_reconciliation", "business_date": bd,
                       "records": sorted(r["recon_id"] for r in recs),
                       "total_diff": total, "max_diff": round(max_diff, 2),
                       "above_materiality": above, "financial_amount": total,
                       "feeds_regulatory_report": True},
        })
    return out


def check_duplicate_exposures(rule, sim_time):
    rows = db.q(
        "SELECT snapshot_date, exposure_id, COUNT(*) AS n FROM exposures_daily "
        "GROUP BY snapshot_date, exposure_id HAVING n > 1")
    by_date: dict[str, list] = {}
    for r in rows:
        by_date.setdefault(r["snapshot_date"], []).append(r["exposure_id"])
    out = []
    for bd, ids in sorted(by_date.items()):
        out.append({
            "fingerprint": f"duplicate_exposures|{bd}",
            "title": f"{len(ids)} duplicate exposure rows for {bd} (source retry)",
            "detail": {"table": "exposures_daily", "business_date": bd,
                       "records": sorted(ids), "financial_amount": 0,
                       "feeds_regulatory_report": False},
        })
    return out


def check_schema_drift_contract(rule, sim_time):
    rows = db.q(
        "SELECT s.*, c.target_table FROM staged_batches s "
        "JOIN connectors c ON c.connector_id = s.connector_id "
        "WHERE s.ingested=0 AND s.reason='contract_violation'")
    out = []
    for r in rows:
        diff = db.jload(r["header_json"], {})
        out.append({
            "fingerprint": f"schema_drift|{r['target_table']}|{r['batch_ref']}",
            "title": f"Data contract violation: batch {r['batch_ref']} does not match "
                     f"{r['target_table']} v{diff.get('contract_version')}",
            "detail": {"table": r["target_table"], "records": [r["batch_ref"]],
                       "batch_ref": r["batch_ref"], "connector_id": r["connector_id"],
                       "contract_diff": diff, "business_date": (r["created_at"] or "")[:10],
                       "financial_amount": 0, "feeds_regulatory_report": False},
        })
    return out


def check_timezone_inconsistency(rule, sim_time):
    rows = db.q("""
        SELECT loaded_at,
               SUM(CASE WHEN rating_date LIKE '%+%' THEN 1 ELSE 0 END) AS tagged,
               SUM(CASE WHEN rating_date NOT LIKE '%+%' THEN 1 ELSE 0 END) AS naive,
               COUNT(*) AS n
        FROM ratings_history GROUP BY loaded_at
        HAVING tagged > 0 AND naive > 0""")
    out = []
    for r in rows:
        recs = db.q("SELECT obligor_id, rating_date FROM ratings_history "
                    "WHERE loaded_at=? AND rating_date LIKE '%+%'", (r["loaded_at"],))
        out.append({
            "fingerprint": f"timezone_inconsistency|ratings_history|{r['loaded_at']}",
            "title": f"Mixed timezone conventions in ratings batch {r['loaded_at'][:10]} "
                     f"({r['tagged']} offset-tagged vs {r['naive']} naive)",
            "detail": {"table": "ratings_history", "batch": r["loaded_at"],
                       "records": sorted(x["obligor_id"] for x in recs),
                       "connector_id": "conn-creditmaster-ratings",
                       "business_date": r["loaded_at"][:10],
                       "financial_amount": 0, "feeds_regulatory_report": False},
        })
    return out


def check_provisioned(rule=None, sim_time=None):
    """Generic auto-provisioned checks for onboarded datasets."""
    out = []
    for chk in db.q("SELECT * FROM provisioned_checks"):
        params = db.jload(chk["params_json"], {})
        dataset = chk["dataset"]
        try:
            if chk["check_type"] == "uniqueness" and params.get("key"):
                key = ",".join(params["key"])
                dupes = db.q(f"SELECT {key}, COUNT(*) n FROM {dataset} GROUP BY {key} HAVING n>1")
                if dupes:
                    out.append({
                        "fingerprint": f"uniqueness|{dataset}",
                        "title": f"Uniqueness check failed on {dataset} ({len(dupes)} duplicate keys)",
                        "detail": {"table": dataset, "records": [str(d) for d in dupes[:50]],
                                   "financial_amount": 0, "feeds_regulatory_report": False},
                        "break_type": "duplicate_exposures", "severity": "medium",
                    })
            elif chk["check_type"] == "completeness":
                for col in params.get("columns", []):
                    nulls = db.scalar(
                        f"SELECT COUNT(*) FROM {dataset} WHERE {col} IS NULL OR {col}=''")
                    total = db.scalar(f"SELECT COUNT(*) FROM {dataset}") or 1
                    if nulls / total > params.get("max_null_rate", 0.01):
                        out.append({
                            "fingerprint": f"completeness|{dataset}|{col}",
                            "title": f"Completeness check failed on {dataset}.{col}",
                            "detail": {"table": dataset, "records": [col],
                                       "financial_amount": 0, "feeds_regulatory_report": False},
                            "break_type": "late_feed", "severity": "medium",
                        })
        except Exception:
            continue
    return out


CHECKERS = {
    "freshness_exposures": check_freshness_exposures,
    "orphaned_exposures": check_orphaned_exposures,
    "rating_staleness": check_rating_staleness,
    "collateral_valuation_gap": check_collateral_valuation_gap,
    "gl_recon_break": check_gl_recon_break,
    "duplicate_exposures": check_duplicate_exposures,
    "schema_drift_contract": check_schema_drift_contract,
    "timezone_inconsistency": check_timezone_inconsistency,
}


def current_candidates(sim_time: str, include_agents: bool = True) -> list[dict]:
    """Run every checker and return current break candidates."""
    candidates = []
    for rule in _rules():
        checker = CHECKERS.get(rule["rule_id"])
        if not checker:
            continue
        for c in checker(rule, sim_time):
            c.setdefault("break_type", rule["break_type"])
            c.setdefault("severity", rule["severity"])
            c.setdefault("kind", "data")
            c.setdefault("source", rule["table"])
            candidates.append(c)
    candidates.extend(check_provisioned(sim_time=sim_time))
    from . import user_rules
    candidates.extend(user_rules.check_user_rules(sim_time))
    from . import anomaly
    candidates.extend(anomaly.check_anomalies(sim_time))
    if include_agents:
        from ..agent_telemetry import metrics as agent_metrics
        candidates.extend(agent_metrics.detect_agent_exceptions(sim_time))
    return candidates


def raise_exceptions(sim_time: str) -> list[str]:
    """Raise any new candidates as exceptions (fingerprint-deduped)."""
    new_ids = []
    for c in current_candidates(sim_time):
        existing = db.q1("SELECT exception_id FROM exceptions WHERE fingerprint=?",
                         (c["fingerprint"],))
        if existing:
            continue
        exc_id = f"EXC-{uuid.uuid4().hex[:10].upper()}"
        with db.tx() as conn:
            conn.execute(
                "INSERT INTO exceptions(exception_id,kind,break_type,severity,source,title,"
                "detail_json,state,fingerprint,created_at,updated_at,detected_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (exc_id, c.get("kind", "data"), c["break_type"], c["severity"],
                 c.get("source", ""), c["title"], db.jdump(c["detail"]),
                 state_machine.DETECTED, c["fingerprint"],
                 sim_time, sim_time, sim_time))
        chain_log.append("exception_detected", exc_id,
                         {"break_type": c["break_type"], "severity": c["severity"],
                          "fingerprint": c["fingerprint"], "title": c["title"]},
                         ts=sim_time)
        state_machine.transition(exc_id, state_machine.TRIAGED, actor="system",
                                 reason=f"auto-triage severity={c['severity']}",
                                 sim_time=sim_time)
        new_ids.append(exc_id)
    return new_ids


def verify_exception(exception_id: str, sim_time: str) -> bool:
    """Post-execution verification: re-run the originating detection rule and
    confirm the exception's fingerprint no longer reproduces."""
    exc = db.q1("SELECT fingerprint FROM exceptions WHERE exception_id=?", (exception_id,))
    if not exc:
        return False
    fps = {c["fingerprint"] for c in current_candidates(sim_time)}
    return exc["fingerprint"] not in fps


def coverage_report() -> dict:
    """Which manifest break types are covered by rules, and which have fired."""
    import json
    with open(config.BREAK_MANIFEST_PATH, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)
    rule_types = {r["break_type"] for r in _rules()}
    detected = {r["break_type"] for r in db.q("SELECT DISTINCT break_type FROM exceptions")}
    rows = []
    for b in manifest["breaks"]:
        rows.append({"break_id": b["break_id"], "break_type": b["break_type"],
                     "rule_covered": b["break_type"] in rule_types,
                     "detected": b["break_type"] in detected})
    return {"breaks": rows,
            "all_covered": all(r["rule_covered"] for r in rows),
            "all_detected": all(r["detected"] for r in rows)}
