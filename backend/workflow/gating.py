"""Config-driven risk gating: scores the selected action in context across
the four dimensions in config/risk_gating.yaml and maps to a tier.
Never hardcoded - editing the YAML changes tiers with no code changes."""
from ..app import config, db

TIERS = ["Low", "Medium", "High", "Critical"]


def score(exc: dict, action: dict, cfg: dict | None = None) -> dict:
    cfg = cfg or config.load_gating_config()
    detail = db.jload(exc.get("detail_json"), {}) or {}
    diag = db.jload(exc.get("diagnosis_json"), {}) or {}
    defaults = action.get("risk_dimension_defaults", {}) or {}
    dims = cfg["dimensions"]
    breakdown = {}

    # regulatory materiality
    reg = dims["regulatory_materiality"]
    feeds = bool(detail.get("feeds_regulatory_report")) or bool(defaults.get("feeds_regulatory_report"))
    reg_score = reg["feeds_regulatory_report"] if feeds else reg["default"]
    breakdown["regulatory_materiality"] = {
        "score": reg_score, "weight": reg["weight"],
        "reason": "feeds a regulatory report (RWA/GL chain)" if feeds
        else "no direct regulatory report dependency"}

    # financial materiality (+ irreversibility penalty)
    fin = dims["financial_materiality"]
    amount = abs(detail.get("financial_amount", 0) or 0)
    fin_score = 0
    for bucket in fin["buckets"]:
        fin_score = bucket["score"]
        if bucket["max"] is None or amount <= bucket["max"]:
            break
    reason = f"affected amount {amount:,.0f}"
    if not action.get("reversible", True):
        fin_score += fin.get("irreversible_penalty", 0)
        reason += " + irreversible action penalty"
    breakdown["financial_materiality"] = {"score": fin_score, "weight": fin["weight"], "reason": reason}

    # model confidence (from diagnosis)
    conf_map = dims["model_confidence"]["map"]
    confidence = (diag.get("confidence") or "none").lower()
    conf_score = conf_map.get(confidence, conf_map["none"])
    breakdown["model_confidence"] = {
        "score": conf_score, "weight": dims["model_confidence"]["weight"],
        "reason": f"diagnosis confidence: {confidence}"}

    # data sensitivity (from the action's declared sensitivity)
    sens_map = dims["data_sensitivity"]["map"]
    sensitivity = (defaults.get("data_sensitivity") or "internal").lower()
    sens_score = sens_map.get(sensitivity, 1)
    breakdown["data_sensitivity"] = {
        "score": sens_score, "weight": dims["data_sensitivity"]["weight"],
        "reason": f"action touches {sensitivity} data"}

    total = sum(d["score"] * d["weight"] for d in breakdown.values())
    tiers = cfg["tiers"]
    if total <= tiers["low_max"]:
        tier = "Low"
    elif total <= tiers["medium_max"]:
        tier = "Medium"
    elif total <= tiers["high_max"]:
        tier = "High"
    else:
        tier = "Critical"

    # tier floors
    floors = cfg.get("tier_floors", {}) or {}
    if exc["break_type"] == "gl_recon_break" and detail.get("above_materiality"):
        floor = floors.get("gl_recon_break_above_materiality")
        if floor and TIERS.index(floor) > TIERS.index(tier):
            tier = floor
            breakdown["tier_floor"] = {"score": None, "weight": None,
                                       "reason": "GL break above materiality floors the tier at Critical"}
    return {"total": total, "tier": tier, "dimensions": breakdown}


def simulate(proposed_tiers: dict) -> dict:
    """What-if governance simulation: replay every exception that has a
    selected action against a proposed tier-threshold change. Read-only -
    config/risk_gating.yaml is untouched; edit the YAML to apply for real."""
    from ..app import db as _db
    from . import actions as actions_mod

    current = config.load_gating_config()
    proposed = {**current, "tiers": {**current["tiers"], **{
        k: float(v) for k, v in (proposed_tiers or {}).items()
        if k in ("low_max", "medium_max", "high_max")}}}

    rows, summary = [], {"evaluated": 0, "changed": 0,
                         "more_oversight": 0, "less_oversight": 0}
    for exc in _db.q("SELECT * FROM exceptions WHERE selected_action IS NOT NULL "
                     "AND selected_action != '' ORDER BY created_at"):
        action = actions_mod.action_by_id(exc["selected_action"])
        if not action:
            continue
        before = score(exc, action, current)
        after = score(exc, action, proposed)
        summary["evaluated"] += 1
        if before["tier"] != after["tier"]:
            summary["changed"] += 1
            escalated = TIERS.index(after["tier"]) > TIERS.index(before["tier"])
            summary["more_oversight" if escalated else "less_oversight"] += 1
            rows.append({
                "exception_id": exc["exception_id"], "title": exc["title"],
                "break_type": exc["break_type"], "action": exc["selected_action"],
                "score": before["total"],
                "tier_before": before["tier"], "tier_after": after["tier"],
                "escalated": escalated,
            })
    return {"current_tiers": current["tiers"], "proposed_tiers": proposed["tiers"],
            "summary": summary, "changes": rows}
