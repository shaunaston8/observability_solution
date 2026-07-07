"""Remediation workflow orchestrator: drives every exception through the
lifecycle state machine - diagnosis, constrained action selection, risk
gating, execution, post-execution verification and automatic rollback."""
from ..app import config, db
from ..detection import engine as detection
from . import actions, chain_log, executors, gating, state_machine as sm


def get_exc(exception_id: str) -> dict:
    return db.q1("SELECT * FROM exceptions WHERE exception_id=?", (exception_id,))


def process_exception(exception_id: str, sim_time: str):
    """TRIAGED -> DIAGNOSED (-> ACTION_PROPOSED -> gate -> maybe execute).
    Runs on the diagnosis worker thread."""
    from ..diagnosis import diagnose as diag_mod
    exc = get_exc(exception_id)
    if not exc or exc["state"] != sm.TRIAGED:
        return
    evaluation = actions.evaluate(exc)
    actions.store_evaluation(exception_id, evaluation, sim_time)
    diagnosis = diag_mod.diagnose(exc, evaluation)
    with db.tx() as conn:
        conn.execute("UPDATE exceptions SET diagnosis_json=?, updated_at=? WHERE exception_id=?",
                     (db.jdump(diagnosis), sim_time, exception_id))
    sm.transition(exception_id, sm.DIAGNOSED, actor="diagnosis-agent",
                  reason=f"root cause diagnosed ({diagnosis.get('source')}, "
                         f"cites {diagnosis.get('cited_runbook_id')}, "
                         f"confidence {diagnosis.get('confidence')})",
                  sim_time=sim_time)
    selected = diagnosis.get("selected_action_id")
    if not selected or selected == "none_recommend_manual":
        return  # stays DIAGNOSED; re-evaluated each tick as data state changes
    propose(exception_id, selected, sim_time)


def propose(exception_id: str, action_id: str, sim_time: str, actor: str = "system"):
    exc = get_exc(exception_id)
    action = actions.action_by_id(action_id)
    evaluation = db.jload(exc["permitted_actions_json"], {}) or {}
    if action_id not in evaluation.get("permitted", []):
        raise ValueError(f"{action_id} is not in the permitted action set")
    risk = gating.score(exc, action)
    with db.tx() as conn:
        conn.execute(
            "UPDATE exceptions SET selected_action=?, risk_tier=?, risk_score_json=?, updated_at=?"
            " WHERE exception_id=?",
            (action_id, risk["tier"], db.jdump(risk), sim_time, exception_id))
    sm.transition(exception_id, sm.ACTION_PROPOSED, actor=actor,
                  reason=f"proposed {action_id} (tier {risk['tier']}, score {risk['total']:.0f})",
                  sim_time=sim_time)
    if risk["tier"] in ("Low", "Medium"):
        sm.transition(exception_id, sm.AUTO_APPROVED, actor="system",
                      reason=f"{risk['tier']} tier auto-approved"
                             + (" (flagged for retrospective review)" if risk["tier"] == "Medium" else ""),
                      sim_time=sim_time, extra={"auto": True})
        with db.tx() as conn:
            conn.execute("UPDATE exceptions SET auto=1 WHERE exception_id=?", (exception_id,))
        execute(exception_id, sim_time, actor="system")
    else:
        sm.transition(exception_id, sm.AWAITING_APPROVAL, actor="system",
                      reason=f"{risk['tier']} tier holds for explicit human approval"
                             + (" - recommend only, human-initiated" if risk["tier"] == "Critical" else ""),
                      sim_time=sim_time)


def execute(exception_id: str, sim_time: str, actor: str = "system"):
    exc = get_exc(exception_id)
    action = actions.action_by_id(exc["selected_action"])
    detail = db.jload(exc["detail_json"], {}) or {}
    sm.transition(exception_id, sm.EXECUTING, actor=actor,
                  reason=f"executing {action['action_id']}", sim_time=sim_time)
    try:
        result = executors.EXECUTORS[action["executor"]](exc, detail, sim_time)
    except Exception as e:
        result = {"before": "execution attempted", "after": f"executor raised: {e}", "error": True}
    chain_log.append("action_executed", exception_id,
                     {"action_id": action["action_id"], **result},
                     actor=actor, ts=sim_time)
    sm.transition(exception_id, sm.VERIFYING, actor="system",
                  reason="re-running originating detection rule", sim_time=sim_time)
    ok = (not result.get("error")) and verify(exc, action, sim_time)
    if ok:
        sm.transition(exception_id, sm.RESOLVED, actor="system",
                      reason="verification passed - break no longer reproduces",
                      sim_time=sim_time)
        chain_log.append("verification_passed", exception_id,
                         {"action_id": action["action_id"]}, ts=sim_time)
        return True
    chain_log.append("verification_failed", exception_id,
                     {"action_id": action["action_id"]}, ts=sim_time)
    if action.get("reversible"):
        sm.transition(exception_id, sm.ROLLBACK, actor="system",
                      reason=f"verification failed - executing rollback procedure "
                             f"{action['rollback_procedure']}", sim_time=sim_time)
        try:
            rb = executors.ROLLBACKS[action["rollback_procedure"]](exc, sim_time)
        except Exception as e:
            rb = {"rollback_error": str(e)}
        chain_log.append("rollback_executed", exception_id,
                         {"procedure": action["rollback_procedure"], **rb}, ts=sim_time)
        sm.transition(exception_id, sm.ESCALATED, actor="system",
                      reason="rolled back and escalated for manual review", sim_time=sim_time)
    else:
        sm.transition(exception_id, sm.ESCALATED, actor="system",
                      reason="verification failed on an irreversible action - "
                             "escalated immediately", sim_time=sim_time)
    return False


def verify(exc: dict, action: dict, sim_time: str) -> bool:
    mode = executors.ACTION_VERIFICATION.get(action["action_id"], "rule_clear")
    detail = db.jload(exc["detail_json"], {}) or {}
    if mode == "rule_clear":
        return detection.verify_exception(exc["exception_id"], sim_time)
    if mode == "task_created":
        return bool(db.q1("SELECT task_id FROM tasks WHERE exception_id=? AND status='open'",
                          (exc["exception_id"],)))
    if mode == "publication_held":
        return bool(db.q1("SELECT id FROM publications WHERE business_date=? AND status='held'",
                          (detail.get("business_date", sim_time[:10]),)))
    if mode == "agent_paused":
        row = db.q1("SELECT status FROM agents WHERE agent_id=?", (detail.get("agent_id"),))
        return bool(row and row["status"] == "paused")
    return False


# --------------------------------------------------------- human actions

def approve(exception_id: str, approver: str, sim_time: str):
    """Maker-checker approval. High needs one human approval; Critical needs
    two DISTINCT approvers (four-eyes) - config/risk_gating.yaml `approvals`.
    Returns True/False (executed + verification result) once fully approved,
    or None while further approvals are still required."""
    exc = get_exc(exception_id)
    if exc["state"] != sm.AWAITING_APPROVAL:
        raise sm.IllegalTransition(f"cannot approve from {exc['state']}")
    approver = (approver or "").strip()
    if not approver:
        raise ValueError("approver name is required")
    cfg = config.load_gating_config().get("approvals", {}) or {}
    required = (cfg.get("required_by_tier", {}) or {}).get(exc["risk_tier"], 1)
    approvals = db.jload(exc["approvals_json"], []) or []
    if cfg.get("four_eyes", True) and any(a["approver"] == approver for a in approvals):
        raise sm.IllegalTransition(
            f"four-eyes control: {approver} has already approved this action - "
            f"the remaining approval must come from a different approver")
    approvals.append({"approver": approver, "ts": sim_time})
    with db.tx() as conn:
        conn.execute("UPDATE exceptions SET approvals_json=?, approver=? WHERE exception_id=?",
                     (db.jdump(approvals),
                      ", ".join(a["approver"] for a in approvals), exception_id))
    chain_log.append("human_approval", exception_id,
                     {"action_id": exc["selected_action"], "decision": "approved",
                      "approval": f"{len(approvals)} of {required}"},
                     actor=approver, ts=sim_time)
    if len(approvals) < required:
        sm.transition(exception_id, sm.AWAITING_APPROVAL, actor=approver,
                      reason=f"approval {len(approvals)} of {required} recorded - "
                             f"holding for a second, distinct approver (four-eyes)",
                      sim_time=sim_time)
        return None
    return execute(exception_id, sim_time, actor=approver)


def reject(exception_id: str, actor: str, reason: str, sim_time: str):
    sm.transition(exception_id, sm.REJECTED, actor=actor,
                  reason=reason or "rejected by reviewer", sim_time=sim_time)


def suppress(exception_id: str, actor: str, reason: str, sim_time: str):
    sm.transition(exception_id, sm.SUPPRESSED, actor=actor,
                  reason=f"suppressed as false positive: {reason}", sim_time=sim_time)


def modify(exception_id: str, new_action_id: str, actor: str, sim_time: str):
    """Modify = choose a *different permitted action*, never free text."""
    exc = get_exc(exception_id)
    evaluation = db.jload(exc["permitted_actions_json"], {}) or {}
    if new_action_id not in evaluation.get("permitted", []):
        raise ValueError(f"{new_action_id} is not in the permitted action set")
    action = actions.action_by_id(new_action_id)
    risk = gating.score(exc, action)
    with db.tx() as conn:
        conn.execute(
            "UPDATE exceptions SET selected_action=?, risk_tier=?, risk_score_json=?, updated_at=?"
            " WHERE exception_id=?",
            (new_action_id, risk["tier"], db.jdump(risk), sim_time, exception_id))
    chain_log.append("action_modified", exception_id,
                     {"new_action_id": new_action_id, "tier": risk["tier"]},
                     actor=actor, ts=sim_time)
    if exc["state"] == sm.AWAITING_APPROVAL:
        sm.transition(exception_id, sm.AWAITING_APPROVAL, actor=actor,
                      reason=f"action modified to {new_action_id}", sim_time=sim_time)
    return risk


# --------------------------------------------------------- re-evaluation

def reevaluate_pending(sim_time: str):
    """Exceptions stuck in DIAGNOSED (no permitted action at diagnosis time)
    are re-evaluated each tick: the same break type can yield different
    permitted sets as data state changes (e.g. a late batch finally lands,
    or an upstream break resolves)."""
    pending = db.q("SELECT * FROM exceptions WHERE state=? AND "
                   "(selected_action IS NULL OR selected_action='')", (sm.DIAGNOSED,))
    for exc in pending:
        evaluation = actions.evaluate(exc)
        actions.store_evaluation(exc["exception_id"], evaluation, sim_time)
        pick = actions.preferred_permitted(exc["break_type"], evaluation["permitted"])
        if pick:
            sm.transition(exc["exception_id"], sm.DIAGNOSED, actor="system",
                          reason=f"preconditions now satisfied for {pick} - re-proposing",
                          sim_time=sim_time)
            propose(exc["exception_id"], pick, sim_time)
