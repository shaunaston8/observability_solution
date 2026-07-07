"""Action catalogue + conditional-logic engine.
At DIAGNOSED time, every catalogue action is evaluated for the exception:
(1) break-type match, then (2) preconditions against live state - producing
the permitted action set. The full evaluation (permitted AND blocked, with
the failed predicate named) is stored for the UI drilldown."""
from ..app import config, db
from .preconditions import PREDICATES


def catalogue() -> list[dict]:
    return config.load_actions_config()["actions"]


def action_by_id(action_id: str) -> dict | None:
    return next((a for a in catalogue() if a["action_id"] == action_id), None)


def evaluate(exc: dict) -> dict:
    """Evaluate the whole catalogue for one exception.
    Returns {"evaluations": [...], "permitted": [action_ids]}."""
    detail = db.jload(exc.get("detail_json"), {}) or {}
    evaluations = []
    for action in catalogue():
        if exc["break_type"] not in action["applicable_break_types"]:
            continue
        checks = []
        permitted = True
        for pre in action.get("preconditions", []):
            fn = PREDICATES.get(pre["predicate"])
            if fn is None:
                passed, reason = False, f"unknown predicate {pre['predicate']}"
            else:
                try:
                    passed, reason = fn(exc, detail, pre.get("params", {}) or {})
                except Exception as e:
                    passed, reason = False, f"predicate error: {e}"
            checks.append({"predicate": pre["predicate"], "passed": passed, "reason": reason})
            permitted = permitted and passed
        evaluations.append({
            "action_id": action["action_id"], "name": action["name"],
            "description": action["description"], "reversible": action["reversible"],
            "rollback_procedure": action["rollback_procedure"],
            "permitted": permitted, "preconditions": checks,
        })
    return {"evaluations": evaluations,
            "permitted": [e["action_id"] for e in evaluations if e["permitted"]]}


def store_evaluation(exception_id: str, evaluation: dict, sim_time: str):
    with db.tx() as conn:
        conn.execute(
            "UPDATE exceptions SET permitted_actions_json=?, updated_at=? WHERE exception_id=?",
            (db.jdump(evaluation), sim_time, exception_id))


# Preferred selection order for rule-based (non-LLM) selection and for
# re-evaluation once a previously blocked action becomes permitted.
PREFERENCE = {
    "late_feed": ["backfill_late_feed"],
    "orphaned_exposure": ["quarantine_record"],
    "duplicate_exposures": ["dedupe_retry_batch", "quarantine_record"],
    "rating_staleness": ["apply_current_rating_rederive_rwa", "flag_rating_for_review"],
    "collateral_valuation_gap": ["request_collateral_revaluation"],
    "gl_recon_break": ["propose_gl_adjustment", "suppress_downstream_publication"],
    "schema_drift": ["remap_schema_field"],
    "timezone_inconsistency": ["normalize_timestamps"],
    "user_rule_breach": ["raise_data_quality_task"],
    "anomaly": ["raise_data_quality_task"],
    # drift waits for the corrected-input rerun (blocked until the upstream
    # data break resolves) rather than reflexively pausing the agent
    "agent_output_drift": ["rerun_agent_corrected_input"],
    "agent_guardrail_cluster": ["pause_agent"],
    "agent_calibration_breach": ["pause_agent"],
    "agent_override_spike": ["pause_agent"],
}


def preferred_permitted(break_type: str, permitted: list[str]) -> str | None:
    prefs = PREFERENCE.get(break_type)
    if prefs is not None:
        # explicit preference list: if none of the preferred actions are
        # permitted yet, select nothing and let re-evaluation retry as data
        # state changes (rather than escalating to a more disruptive action)
        return next((aid for aid in prefs if aid in permitted), None)
    return permitted[0] if permitted else None
