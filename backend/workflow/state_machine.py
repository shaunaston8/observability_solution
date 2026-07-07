"""Exception lifecycle state machine.
Illegal transitions raise IllegalTransition - they are impossible in code,
not just avoided. Every transition is persisted to the hash-chained log."""
from ..app import db
from . import chain_log

DETECTED = "DETECTED"
TRIAGED = "TRIAGED"
DIAGNOSED = "DIAGNOSED"
ACTION_PROPOSED = "ACTION_PROPOSED"
AWAITING_APPROVAL = "AWAITING_APPROVAL"
AUTO_APPROVED = "AUTO_APPROVED"
EXECUTING = "EXECUTING"
VERIFYING = "VERIFYING"
RESOLVED = "RESOLVED"
ROLLBACK = "ROLLBACK"
ESCALATED = "ESCALATED"
REJECTED = "REJECTED"
SUPPRESSED = "SUPPRESSED"

TERMINAL = {RESOLVED, REJECTED, SUPPRESSED}

_BASE = {
    DETECTED: {TRIAGED},
    TRIAGED: {DIAGNOSED},
    DIAGNOSED: {ACTION_PROPOSED, ESCALATED, DIAGNOSED},  # self-loop: re-evaluation
    ACTION_PROPOSED: {AWAITING_APPROVAL, AUTO_APPROVED, ACTION_PROPOSED},
    AWAITING_APPROVAL: {EXECUTING, AWAITING_APPROVAL},
    AUTO_APPROVED: {EXECUTING},
    EXECUTING: {VERIFYING},
    VERIFYING: {RESOLVED, ROLLBACK, ESCALATED},
    ROLLBACK: {ESCALATED},
    ESCALATED: {ACTION_PROPOSED},  # manual re-propose after review
    RESOLVED: set(),
    REJECTED: set(),
    SUPPRESSED: set(),
}

# Human can REJECT or SUPPRESS from any non-terminal state.
ALLOWED = {s: (targets | ({REJECTED, SUPPRESSED} if s not in TERMINAL else set()))
           for s, targets in _BASE.items()}


class IllegalTransition(Exception):
    pass


def transition(exception_id: str, to_state: str, actor: str = "system",
               reason: str = "", sim_time: str | None = None, extra: dict | None = None):
    exc = db.q1("SELECT exception_id, state FROM exceptions WHERE exception_id=?",
                (exception_id,))
    if not exc:
        raise IllegalTransition(f"unknown exception {exception_id}")
    frm = exc["state"]
    if to_state not in ALLOWED.get(frm, set()):
        raise IllegalTransition(f"{frm} -> {to_state} is not a legal transition")
    ts = sim_time or db.state_get("sim_time") or ""
    with db.tx() as conn:
        if to_state == RESOLVED:
            conn.execute(
                "UPDATE exceptions SET state=?, updated_at=?, resolved_at=? WHERE exception_id=?",
                (to_state, ts, ts, exception_id))
        else:
            conn.execute(
                "UPDATE exceptions SET state=?, updated_at=? WHERE exception_id=?",
                (to_state, ts, exception_id))
    payload = {"from": frm, "to": to_state, "reason": reason}
    if extra:
        payload.update(extra)
    chain_log.append("state_transition", exception_id, payload, actor=actor, ts=ts)
    return to_state
