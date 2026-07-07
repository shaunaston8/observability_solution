"""Live KPIs and RDARR health scorecards (accuracy, completeness, timeliness,
adaptability) per domain."""
from datetime import datetime

from . import db

OPEN = "('RESOLVED','REJECTED','SUPPRESSED')"
SEV_WEIGHT = {"low": 5, "medium": 12, "high": 25, "critical": 40}

TABLE_DOMAIN = {
    "exposures_daily": "Credit Exposures", "facilities": "Credit Exposures",
    "obligors": "Ratings", "ratings_history": "Ratings",
    "collateral": "Collateral", "gl_reconciliation": "Finance Reconciliation",
    "limits_covenants": "Limits & Covenants", "agent_telemetry": "AI Agents",
}
BREAK_METRIC = {
    "late_feed": "timeliness", "orphaned_exposure": "completeness",
    "duplicate_exposures": "completeness", "rating_staleness": "accuracy",
    "collateral_valuation_gap": "accuracy", "gl_recon_break": "accuracy",
    "schema_drift": "adaptability", "timezone_inconsistency": "adaptability",
    "agent_output_drift": "accuracy", "agent_calibration_breach": "accuracy",
    "agent_override_spike": "completeness", "agent_guardrail_cluster": "adaptability",
}
METRICS = ["accuracy", "completeness", "timeliness", "adaptability"]


def _hours(a: str, b: str) -> float:
    try:
        return max((datetime.fromisoformat(b) - datetime.fromisoformat(a))
                   .total_seconds() / 3600.0, 0.0)
    except (TypeError, ValueError):
        return 0.0


def kpi_summary(sim_time: str) -> dict:
    resolved = db.q("SELECT detected_at, resolved_at, detail_json, auto FROM exceptions "
                    "WHERE state='RESOLVED'")
    mttr = round(sum(_hours(r["detected_at"], r["resolved_at"]) for r in resolved)
                 / len(resolved), 1) if resolved else None
    # MTTD: break effective (business date EOD) -> detection
    all_exc = db.q("SELECT detected_at, detail_json FROM exceptions")
    mttd_vals = []
    for r in all_exc:
        detail = db.jload(r["detail_json"], {}) or {}
        bd = detail.get("business_date")
        if bd and r["detected_at"]:
            mttd_vals.append(_hours(f"{bd}T00:00:00", r["detected_at"]))
    mttd = round(sum(mttd_vals) / len(mttd_vals), 1) if mttd_vals else None
    auto_resolved = sum(1 for r in resolved if r["auto"])
    incidents_reaching_reports = db.scalar(
        "SELECT COUNT(*) FROM publications WHERE status='published' "
        "AND had_open_high_exceptions > 0") or 0
    open_by_sev = {r["severity"]: r["n"] for r in db.q(
        f"SELECT severity, COUNT(*) n FROM exceptions WHERE state NOT IN {OPEN} GROUP BY severity")}
    # daily trend for MTTD/MTTR movement during replay
    trend = db.q(f"""
        SELECT substr(detected_at,1,10) AS day,
               COUNT(*) AS detected,
               SUM(CASE WHEN state='RESOLVED' THEN 1 ELSE 0 END) AS resolved
        FROM exceptions GROUP BY day ORDER BY day""")
    return {
        "mttd_hours": mttd, "mttr_hours": mttr,
        "auto_resolved": auto_resolved,
        "fte_hours_released": round(auto_resolved * 1.5, 1),
        "incidents_reaching_reports": incidents_reaching_reports,
        "open_exceptions": open_by_sev,
        "total_exceptions": db.scalar("SELECT COUNT(*) FROM exceptions") or 0,
        "resolved_exceptions": len(resolved),
        "trend": trend,
    }


def domain_tables(domain: str) -> list[str]:
    """Tables belonging to a domain: the static map plus onboarded datasets."""
    tables = [t for t, d in TABLE_DOMAIN.items() if d == domain]
    for c in db.q("SELECT target_table, target_domain FROM connectors"):
        if c["target_domain"] == domain and c["target_table"] not in tables:
            tables.append(c["target_table"])
    return tables


def _table_stats(table: str) -> dict | None:
    if not db.q1("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)):
        return None
    cols = [r["name"] for r in db.q(f"PRAGMA table_info({table})")]
    ts_col = "loaded_at" if "loaded_at" in cols else ("timestamp" if "timestamp" in cols else None)
    return {
        "rows": db.scalar(f"SELECT COUNT(*) FROM {table}") or 0,
        "latest_loaded_at": db.scalar(f"SELECT MAX({ts_col}) FROM {table}") if ts_col else None,
        "columns": len(cols),
    }


def domain_detail(domain: str, sim_time: str) -> dict:
    """Drilldown behind a health scorecard: datasets, rules run, exceptions."""
    from ..app import config as cfg
    from ..connectors import contracts as contracts_mod

    tables = domain_tables(domain)

    # datasets: stats + connector + contract per table
    datasets = []
    for t in tables:
        stats = _table_stats(t)
        if stats is None:
            continue
        conn = db.q1("SELECT name, type, schedule, last_sync, sync_health "
                     "FROM connectors WHERE target_table=?", (t,))
        contract = contracts_mod.latest_contract(t)
        datasets.append({"dataset": t, **stats, "connector": conn,
                         "contract_version": contract["version"] if contract else None,
                         "freshness_expectation": (contract or {}).get("freshness_expectation")})

    # exceptions in this domain (agent kind for AI Agents, else by detail.table)
    exc_rows = db.q("SELECT * FROM exceptions ORDER BY created_at DESC")
    exceptions = []
    for e in exc_rows:
        detail = db.jload(e["detail_json"], {}) or {}
        e_domain = ("AI Agents" if e["kind"] == "agent"
                    else TABLE_DOMAIN.get(detail.get("table", ""), "Credit Exposures"))
        if e_domain == domain:
            exceptions.append({k: e[k] for k in
                               ("exception_id", "kind", "break_type", "severity", "source",
                                "title", "state", "risk_tier", "detected_at", "resolved_at",
                                "selected_action", "auto")})
    by_type_total, by_type_open = {}, {}
    for e in exceptions:
        by_type_total[e["break_type"]] = by_type_total.get(e["break_type"], 0) + 1
        if e["state"] not in ("RESOLVED", "REJECTED", "SUPPRESSED"):
            by_type_open[e["break_type"]] = by_type_open.get(e["break_type"], 0) + 1

    # rules run against this domain's datasets (continuous, every replay tick)
    rules = []
    for r in cfg.load_detection_config()["rules"]:
        if r["table"] in tables:
            rules.append({
                "rule_id": r["rule_id"], "break_type": r["break_type"],
                "dataset": r["table"], "severity": r["severity"],
                "description": r["description"], "kind": "detection_rule",
                "schedule": "every replay tick",
                "metric": BREAK_METRIC.get(r["break_type"], "accuracy"),
                "total_exceptions": by_type_total.get(r["break_type"], 0),
                "open_exceptions": by_type_open.get(r["break_type"], 0),
            })
    # auto-provisioned baseline checks for onboarded datasets
    for chk in db.q("SELECT * FROM provisioned_checks"):
        if chk["dataset"] in tables:
            rules.append({
                "rule_id": f"{chk['dataset']}.{chk['check_type']}",
                "break_type": chk["check_type"], "dataset": chk["dataset"],
                "severity": "medium", "kind": "auto_provisioned",
                "description": f"Baseline {chk['check_type']} check auto-provisioned at onboarding "
                               f"({chk['params_json']})",
                "schedule": "every replay tick", "metric": "completeness",
                "total_exceptions": 0, "open_exceptions": 0,
            })
    # user-defined rules targeting this domain's datasets
    from ..detection import user_rules as user_rules_mod
    for r in user_rules_mod.list_rules():
        if r["dataset"] in tables:
            rules.append({
                "rule_id": f"user.{r['rule_id']}: {r['name']}",
                "break_type": "user_rule_breach", "dataset": r["dataset"],
                "severity": r["severity"],
                "kind": "user_defined" + ("" if r["enabled"] else " (disabled)"),
                "description": f"{r['check_type']} {db.jdump(r['params'])}",
                "schedule": "every replay tick", "metric": r["category"],
                "total_exceptions": r["total_exceptions"],
                "open_exceptions": r["open_exceptions"],
            })

    return {"domain": domain, "datasets": datasets, "rules": rules,
            "exceptions": exceptions, "sim_time": sim_time}


def scorecards(sim_time: str) -> list[dict]:
    from ..detection import sla as sla_mod
    open_exc = db.q(f"SELECT break_type, severity, detail_json, kind, source "
                    f"FROM exceptions WHERE state NOT IN {OPEN}")
    domains: dict[str, dict] = {}
    for name in ["Credit Exposures", "Ratings", "Collateral",
                 "Finance Reconciliation", "Limits & Covenants", "AI Agents"]:
        domains[name] = {m: 100 for m in METRICS}
    for e in open_exc:
        detail = db.jload(e["detail_json"], {}) or {}
        domain = ("AI Agents" if e["kind"] == "agent"
                  else TABLE_DOMAIN.get(detail.get("table", ""), "Credit Exposures"))
        # user-defined rules carry their RDARR category on the exception detail
        metric = detail.get("metric") or BREAK_METRIC.get(e["break_type"], "accuracy")
        domains.setdefault(domain, {m: 100 for m in METRICS})
        domains[domain][metric] = max(0, domains[domain][metric]
                                      - SEV_WEIGHT.get(e["severity"], 10))
    slas = {s["domain"]: s for s in sla_mod.sla_status(sim_time)}
    out = []
    for name, metrics in domains.items():
        sla = slas.get(name)
        if sla and sla["misses"] > 0:
            metrics["timeliness"] = max(0, min(metrics["timeliness"],
                                               100 - int(sla["budget_burn_pct"] / 4)))
        overall = round(sum(metrics.values()) / len(metrics))
        out.append({"domain": name, "metrics": metrics, "overall": overall,
                    "status": "red" if overall < 60 else ("amber" if overall < 85 else "green"),
                    "sla": ({k: sla[k] for k in ("budget_burn_pct", "misses",
                                                 "status", "deadline", "target")}
                            if sla else None)})
    return out
