"""User-defined detection rules.

Domain experts compose rules from parameterized templates - never free-form
SQL - keeping the platform's governed, declarative philosophy: humans define
the vocabulary (category -> check template -> parameters), the engine
executes it. Breaches raise user_rule_breach exceptions into the same unified
feed, scorecards, diagnosis and remediation loop as built-in rules.

Categories map to RDARR metrics:
  accuracy     -> range_check   (column values within [min, max])
  completeness -> null_rate     (null/blank share of a column <= threshold)
               -> uniqueness    (no duplicate keys)
  timeliness   -> freshness     (latest load no older than N hours of sim time)
"""
from datetime import datetime

from ..app import db, kpis

CHECK_TYPES_BY_CATEGORY = {
    "accuracy": ["range_check"],
    "completeness": ["null_rate", "uniqueness"],
    "timeliness": ["freshness"],
}
SEVERITIES = ("low", "medium", "high")

# platform tables are not valid rule targets
_EXCLUDED_TABLES = {"agent_telemetry"}


def rule_targets() -> dict[str, list[str]]:
    """Datasets a rule may target, with their columns (for the builder UI)."""
    tables = [t for t in kpis.TABLE_DOMAIN if t not in _EXCLUDED_TABLES]
    for c in db.q("SELECT target_table FROM connectors"):
        if c["target_table"] not in tables:
            tables.append(c["target_table"])
    out = {}
    for t in tables:
        cols = _table_columns(t)
        if cols:
            out[t] = cols
    return out


def _table_columns(table: str) -> list[str] | None:
    if not db.q1("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)):
        return None
    return [r["name"] for r in db.q(f"PRAGMA table_info({table})")]


def validate(payload: dict) -> tuple[dict | None, str | None]:
    """Validate a rule definition against live schema. Returns (clean, error)."""
    name = (payload.get("name") or "").strip()
    dataset = (payload.get("dataset") or "").strip()
    category = payload.get("category")
    check_type = payload.get("check_type")
    severity = payload.get("severity", "medium")
    params = payload.get("params") or {}

    if not name:
        return None, "rule name is required"
    if category not in CHECK_TYPES_BY_CATEGORY:
        return None, f"category must be one of {list(CHECK_TYPES_BY_CATEGORY)}"
    if check_type not in CHECK_TYPES_BY_CATEGORY[category]:
        return None, (f"check_type '{check_type}' is not valid for category "
                      f"'{category}' (allowed: {CHECK_TYPES_BY_CATEGORY[category]})")
    if severity not in SEVERITIES:
        return None, f"severity must be one of {SEVERITIES}"
    cols = _table_columns(dataset)
    if cols is None or dataset in _EXCLUDED_TABLES:
        return None, f"unknown dataset '{dataset}'"

    clean_params = {}
    if check_type == "range_check":
        col = params.get("column")
        if col not in cols:
            return None, f"column '{col}' not found on {dataset}"
        lo, hi = params.get("min"), params.get("max")
        if lo in (None, "") and hi in (None, ""):
            return None, "range_check needs a min and/or max bound"
        try:
            clean_params = {"column": col,
                            "min": None if lo in (None, "") else float(lo),
                            "max": None if hi in (None, "") else float(hi)}
        except (TypeError, ValueError):
            return None, "min/max must be numeric"
    elif check_type == "null_rate":
        col = params.get("column")
        if col not in cols:
            return None, f"column '{col}' not found on {dataset}"
        try:
            rate = float(params.get("max_null_rate", 0.0))
        except (TypeError, ValueError):
            return None, "max_null_rate must be numeric"
        if not 0 <= rate < 1:
            return None, "max_null_rate must be in [0, 1)"
        clean_params = {"column": col, "max_null_rate": rate}
    elif check_type == "uniqueness":
        key = [k.strip() for k in str(params.get("key", "")).split(",") if k.strip()]
        bad = [k for k in key if k not in cols]
        if not key or bad:
            return None, f"uniqueness key columns invalid: {bad or 'none given'}"
        clean_params = {"key": key}
    elif check_type == "freshness":
        if "loaded_at" not in cols:
            return None, f"{dataset} has no loaded_at column to check freshness on"
        try:
            hours = float(params.get("max_age_hours"))
        except (TypeError, ValueError):
            return None, "max_age_hours must be numeric"
        if hours <= 0:
            return None, "max_age_hours must be positive"
        clean_params = {"max_age_hours": hours}

    return {"name": name, "dataset": dataset, "category": category,
            "check_type": check_type, "severity": severity,
            "params": clean_params}, None


# ------------------------------------------------------------------- CRUD

def list_rules() -> list[dict]:
    rows = db.q("SELECT * FROM user_rules ORDER BY rule_id")
    for r in rows:
        r["params"] = db.jload(r.pop("params_json"), {})
        fp = f"user_rule_breach|{r['rule_id']}"
        r["total_exceptions"] = db.scalar(
            "SELECT COUNT(*) FROM exceptions WHERE fingerprint=?", (fp,)) or 0
        r["open_exceptions"] = db.scalar(
            "SELECT COUNT(*) FROM exceptions WHERE fingerprint=? "
            "AND state NOT IN ('RESOLVED','REJECTED','SUPPRESSED')", (fp,)) or 0
    return rows


def create_rule(clean: dict, created_by: str = "demo") -> dict:
    with db.tx() as conn:
        cur = conn.execute(
            "INSERT INTO user_rules(name,dataset,category,check_type,params_json,"
            "severity,enabled,created_by,created_at) VALUES(?,?,?,?,?,?,1,?,?)",
            (clean["name"], clean["dataset"], clean["category"], clean["check_type"],
             db.jdump(clean["params"]), clean["severity"], created_by,
             db.state_get("sim_time") or datetime.now().isoformat()))
        rule_id = cur.lastrowid
    return next(r for r in list_rules() if r["rule_id"] == rule_id)


def set_enabled(rule_id: int, enabled: bool):
    with db.tx() as conn:
        conn.execute("UPDATE user_rules SET enabled=? WHERE rule_id=?",
                     (1 if enabled else 0, rule_id))


def delete_rule(rule_id: int):
    with db.tx() as conn:
        conn.execute("DELETE FROM user_rules WHERE rule_id=?", (rule_id,))


# -------------------------------------------------------------- evaluation

def evaluate(dataset: str, check_type: str, params: dict, sim_time: str) -> dict:
    """Dry-run/live evaluation of one rule. Column/table names were validated
    against live schema before reaching here - no free-form SQL."""
    idcol = _table_columns(dataset)[0]

    if check_type == "range_check":
        col, lo, hi = params["column"], params.get("min"), params.get("max")
        conds, args = [], []
        if lo is not None:
            conds.append(f"{col} < ?"); args.append(lo)
        if hi is not None:
            conds.append(f"{col} > ?"); args.append(hi)
        where = f"{col} IS NOT NULL AND ({' OR '.join(conds)})"
        count = db.scalar(f"SELECT COUNT(*) FROM {dataset} WHERE {where}", tuple(args)) or 0
        sample = [f"{r[idcol]}: {col}={r[col]}" for r in
                  db.q(f"SELECT {idcol}, {col} FROM {dataset} WHERE {where} LIMIT 10", tuple(args))]
        return {"breached": count > 0, "count": count, "sample": sample,
                "summary": f"{count} row(s) with {col} outside "
                           f"[{lo if lo is not None else '-inf'}, {hi if hi is not None else 'inf'}]"}

    if check_type == "null_rate":
        col, cap = params["column"], params["max_null_rate"]
        total = db.scalar(f"SELECT COUNT(*) FROM {dataset}") or 0
        nulls = db.scalar(f"SELECT COUNT(*) FROM {dataset} WHERE {col} IS NULL OR {col}=''") or 0
        rate = nulls / total if total else 0.0
        return {"breached": total > 0 and rate > cap, "count": nulls,
                "sample": [f"null rate {rate:.2%} vs cap {cap:.2%}"],
                "summary": f"{col} null rate {rate:.2%} (cap {cap:.2%}, {nulls}/{total} rows)"}

    if check_type == "uniqueness":
        key = ",".join(params["key"])
        dupes = db.q(f"SELECT {key}, COUNT(*) n FROM {dataset} GROUP BY {key} "
                     "HAVING n > 1 LIMIT 10")
        count = db.scalar(f"SELECT COUNT(*) FROM (SELECT {key} FROM {dataset} "
                          f"GROUP BY {key} HAVING COUNT(*) > 1)") or 0
        return {"breached": count > 0, "count": count,
                "sample": [f"{dict(d)}" for d in dupes],
                "summary": f"{count} duplicate key(s) on ({key})"}

    if check_type == "freshness":
        latest = db.scalar(f"SELECT MAX(loaded_at) FROM {dataset}")
        if not latest:
            return {"breached": True, "count": 0, "sample": [],
                    "summary": f"{dataset} has never been loaded"}
        age_h = (datetime.fromisoformat(sim_time) - datetime.fromisoformat(latest)
                 ).total_seconds() / 3600.0
        cap = params["max_age_hours"]
        return {"breached": age_h > cap, "count": 1 if age_h > cap else 0,
                "sample": [f"latest load {latest}"],
                "summary": f"latest load {age_h:.1f}h old (cap {cap:.0f}h)"}

    raise ValueError(f"unknown check_type {check_type}")


def check_user_rules(sim_time: str) -> list[dict]:
    """Detection candidates for the unified exceptions feed."""
    candidates = []
    for r in db.q("SELECT * FROM user_rules WHERE enabled=1"):
        params = db.jload(r["params_json"], {})
        try:
            result = evaluate(r["dataset"], r["check_type"], params, sim_time)
        except Exception:
            continue  # dataset dropped/renamed since the rule was written
        if not result["breached"]:
            continue
        candidates.append({
            "fingerprint": f"user_rule_breach|{r['rule_id']}",
            "break_type": "user_rule_breach", "severity": r["severity"],
            "kind": "data", "source": r["dataset"],
            "title": f"User rule '{r['name']}' breached on {r['dataset']}: {result['summary']}",
            "detail": {"table": r["dataset"], "records": result["sample"],
                       "rule_id": r["rule_id"], "rule_name": r["name"],
                       "check_type": r["check_type"], "params": params,
                       "metric": r["category"],       # scorecard metric override
                       "breach_count": result["count"],
                       "business_date": sim_time[:10],
                       "financial_amount": 0, "feeds_regulatory_report": False},
        })
    return candidates
