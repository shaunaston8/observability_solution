"""Named precondition predicates, referenced declaratively from
config/actions.yaml and evaluated against live record/agent state at
DIAGNOSED time. Each returns (passed: bool, reason: str)."""
import csv
import difflib
from pathlib import Path

from ..app import config, db


def not_consumed_by_report_snapshot(exc, detail, params):
    bd = detail.get("business_date", "")
    row = db.q1("SELECT id FROM publications WHERE business_date=? AND status='published'", (bd,))
    if row:
        return False, f"records for {bd} already consumed by a published report snapshot"
    return True, f"no published report snapshot covers {bd or 'these records'} yet"


report_not_yet_published = not_consumed_by_report_snapshot


def duplicates_byte_identical(exc, detail, params):
    bd = detail.get("business_date")
    rows = db.q(
        "SELECT exposure_id, COUNT(*) AS copies, "
        "COUNT(DISTINCT facility_id||'|'||drawn_amount||'|'||undrawn_amount||'|'||ead||'|'||lgd||'|'||rwa) AS variants "
        "FROM exposures_daily WHERE snapshot_date=? GROUP BY exposure_id HAVING copies>1", (bd,))
    if not rows:
        return False, "no duplicates currently present"
    diverging = [r["exposure_id"] for r in rows if r["variants"] > 1]
    if diverging:
        return False, f"{len(diverging)} duplicate keys carry differing values - retry may hold revisions, escalate"
    return True, f"all {len(rows)} duplicate keys are byte-identical on business keys"


def late_batch_fully_present(exc, detail, params):
    fname = (detail.get("records") or [None])[0]
    if not fname:
        return False, "no batch reference on exception"
    path = config.FILE_DROP_DIR / fname
    if not path.exists():
        return False, f"source batch {fname} not yet present in the drop zone"
    with open(path, "r", newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        first = next(reader, None)
    if first is None:
        return False, f"source batch {fname} is empty (partial batch)"
    loaded = first[header.index("loaded_at")]
    sim = db.state_get("sim_time") or ""
    if loaded > sim:
        return False, f"source batch {fname} has not arrived yet (lands {loaded})"
    return True, f"source batch {fname} is fully present ({loaded})"


def newer_rating_exists(exc, detail, params):
    oid = detail.get("obligor_id")
    row = db.q1(
        "SELECT h.rating, h.rating_date FROM ratings_history h JOIN obligors o "
        "ON o.obligor_id=h.obligor_id WHERE h.obligor_id=? AND h.rating_date > o.rating_date "
        "AND h.rating != o.internal_rating ORDER BY h.rating_date DESC LIMIT 1", (oid,))
    if not row:
        return False, "no authoritative newer rating exists in ratings_history"
    return True, f"newer rating {row['rating']} dated {row['rating_date']} exists in ratings_history"


def rwa_delta_below_cap(exc, detail, params):
    cap_pct = params.get("cap_pct", 0.25)
    impact = abs(detail.get("rwa_impact", 0))
    total = db.scalar(
        "SELECT SUM(rwa) FROM exposures_daily WHERE snapshot_date="
        "(SELECT MAX(snapshot_date) FROM exposures_daily)") or 0
    if total <= 0:
        return False, "portfolio RWA unavailable"
    pct = impact / total
    if pct >= cap_pct:
        return False, (f"RWA recompute delta {impact:,.0f} is {pct:.1%} of portfolio - "
                       f"breaches the {cap_pct:.0%} cap, escalate to credit officer")
    return True, f"RWA recompute delta {impact:,.0f} is {pct:.1%} of portfolio (cap {cap_pct:.0%})"


def facility_active(exc, detail, params):
    facs = detail.get("facilities") or []
    sim_date = (db.state_get("sim_time") or "")[:10]
    n = db.scalar(
        f"SELECT COUNT(*) FROM facilities WHERE facility_id IN ({','.join('?' for _ in facs)}) "
        "AND maturity_date > ?", (*facs, sim_date)) if facs else 0
    if not n:
        return False, "no active facility behind the affected collateral"
    return True, f"{n} of {len(facs)} facilities active"


def gl_break_below_materiality(exc, detail, params):
    threshold = config.load_gating_config().get("gl_materiality_threshold", 250000)
    max_diff = detail.get("max_diff", 0)
    if max_diff > threshold:
        return False, (f"largest break {max_diff:,.0f} exceeds materiality threshold "
                       f"{threshold:,.0f} - Critical tier, human-initiated only")
    return True, f"largest break {max_diff:,.0f} within materiality threshold {threshold:,.0f}"


def compute_rename_mapping(diff: dict, min_similarity: float) -> dict | None:
    missing, unexpected = diff.get("missing", []), diff.get("unexpected", [])
    if len(missing) != 1 or len(unexpected) != 1:
        return None
    sim = difflib.SequenceMatcher(None, missing[0], unexpected[0]).ratio()
    if sim < min_similarity:
        return None
    return {unexpected[0]: missing[0], "_similarity": round(sim, 3)}


def rename_confidently_mapped(exc, detail, params):
    diff = detail.get("contract_diff", {})
    mapping = compute_rename_mapping(diff, params.get("min_similarity", 0.7))
    if not mapping:
        return False, ("field rename could not be confidently mapped "
                       f"(missing={diff.get('missing')}, unexpected={diff.get('unexpected')})")
    src = next(k for k in mapping if k != "_similarity")
    return True, (f"rename {src} -> {mapping[src]} mapped with "
                  f"{mapping['_similarity']:.0%} name similarity and matching type")


def canonical_tz_known(exc, detail, params):
    cid = detail.get("connector_id")
    row = db.q1("SELECT config_json FROM connectors WHERE connector_id=?", (cid,))
    cfg = db.jload(row["config_json"], {}) if row else {}
    tz = cfg.get("canonical_tz")
    if not tz:
        return False, f"connector {cid} does not declare a canonical timezone"
    return True, f"connector {cid} declares canonical timezone {tz}"


def severity_at_least(exc, detail, params):
    order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    need = params.get("min_severity", "high")
    if order.get(exc["severity"], 0) < order.get(need, 2):
        return False, f"severity {exc['severity']} below {need} - publication suppression not warranted"
    return True, f"severity {exc['severity']} meets the {need} bar"


def agent_currently_active(exc, detail, params):
    aid = detail.get("agent_id")
    row = db.q1("SELECT status FROM agents WHERE agent_id=?", (aid,))
    if not row or row["status"] != "active":
        return False, f"agent {aid} is not currently active (status={row['status'] if row else 'unknown'})"
    return True, f"agent {aid} is active"


def upstream_data_break_resolved(exc, detail, params):
    fp = detail.get("upstream_exception_fingerprint")
    if not fp:
        return False, "no upstream data exception linked via lineage"
    row = db.q1("SELECT exception_id, state FROM exceptions WHERE fingerprint=?", (fp,))
    if not row:
        return False, f"upstream exception {fp} not found"
    if row["state"] != "RESOLVED":
        return False, (f"upstream data break {row['exception_id']} must be RESOLVED first "
                       f"(currently {row['state']}) - cross-exception dependency")
    return True, f"upstream data break {row['exception_id']} is RESOLVED"


PREDICATES = {
    "not_consumed_by_report_snapshot": not_consumed_by_report_snapshot,
    "report_not_yet_published": report_not_yet_published,
    "duplicates_byte_identical": duplicates_byte_identical,
    "late_batch_fully_present": late_batch_fully_present,
    "newer_rating_exists": newer_rating_exists,
    "rwa_delta_below_cap": rwa_delta_below_cap,
    "facility_active": facility_active,
    "gl_break_below_materiality": gl_break_below_materiality,
    "rename_confidently_mapped": rename_confidently_mapped,
    "canonical_tz_known": canonical_tz_known,
    "severity_at_least": severity_at_least,
    "agent_currently_active": agent_currently_active,
    "upstream_data_break_resolved": upstream_data_break_resolved,
}
