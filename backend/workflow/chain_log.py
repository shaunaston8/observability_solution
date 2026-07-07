"""Append-only, hash-chained remediation log.
Each row stores sha256(previous_row_hash + canonical_json(row_payload)).
Tampering with any historical row breaks verification from that point on."""
import hashlib
from datetime import datetime, timezone

from ..app import db

GENESIS = "GENESIS"


def _row_body(ts, event_type, exception_id, actor, payload_json):
    return db.jdump({
        "ts": ts, "event_type": event_type, "exception_id": exception_id,
        "actor": actor, "payload": payload_json,
    })


def append(event_type: str, exception_id: str | None, payload: dict,
           actor: str = "system", ts: str | None = None) -> str:
    ts = ts or datetime.now(timezone.utc).isoformat()
    payload_json = db.jdump(payload)
    with db.tx() as conn:
        row = conn.execute(
            "SELECT hash FROM remediation_log ORDER BY seq DESC LIMIT 1").fetchone()
        prev_hash = row["hash"] if row else GENESIS
        body = _row_body(ts, event_type, exception_id, actor, payload_json)
        h = hashlib.sha256((prev_hash + body).encode("utf-8")).hexdigest()
        conn.execute(
            "INSERT INTO remediation_log(ts,event_type,exception_id,actor,payload_json,prev_hash,hash)"
            " VALUES(?,?,?,?,?,?,?)",
            (ts, event_type, exception_id, actor, payload_json, prev_hash, h))
    return h


def verify() -> dict:
    """Walk the chain and recompute every hash."""
    rows = db.q("SELECT * FROM remediation_log ORDER BY seq")
    prev = GENESIS
    for r in rows:
        body = _row_body(r["ts"], r["event_type"], r["exception_id"], r["actor"], r["payload_json"])
        expected = hashlib.sha256((prev + body).encode("utf-8")).hexdigest()
        if r["prev_hash"] != prev or r["hash"] != expected:
            return {"valid": False, "broken_at_seq": r["seq"], "entries": len(rows)}
        prev = r["hash"]
    return {"valid": True, "broken_at_seq": None, "entries": len(rows)}


def entries(limit: int = 200) -> list[dict]:
    rows = db.q("SELECT * FROM remediation_log ORDER BY seq DESC LIMIT ?", (limit,))
    for r in rows:
        r["payload"] = db.jload(r.pop("payload_json"), {})
    return rows
