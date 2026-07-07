"""Incident correlation: related exceptions are clustered into one incident
so the golden path reads as a single board-legible object instead of three
separate alerts. Derived on the fly (stateless) via union-find over:
  1. lineage links   - an agent exception's upstream_exception_fingerprint
  2. locality        - data exceptions on the same table and business date
  3. agent locality  - exceptions on the same agent and business date
Only clusters of two or more exceptions become incidents."""
import hashlib

from ..app import db

OPEN_STATES_EXCLUDED = ("RESOLVED", "REJECTED", "SUPPRESSED")
SEV_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def build_incidents() -> list[dict]:
    excs = db.q("SELECT * FROM exceptions ORDER BY created_at")
    if not excs:
        return []
    details = {e["exception_id"]: (db.jload(e["detail_json"], {}) or {}) for e in excs}
    by_fp = {e["fingerprint"]: e["exception_id"] for e in excs}

    parent = {e["exception_id"]: e["exception_id"] for e in excs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # 1. lineage links (drift -> the upstream data break it traced to)
    for e in excs:
        up = details[e["exception_id"]].get("upstream_exception_fingerprint")
        if up and up in by_fp:
            union(e["exception_id"], by_fp[up])

    # 2. same table + same business date; 3. same agent + same business date
    groups: dict[tuple, list[str]] = {}
    for e in excs:
        d = details[e["exception_id"]]
        bd = d.get("business_date")
        if not bd:
            continue
        key = (("agent", d.get("agent_id"), bd) if e["kind"] == "agent"
               else ("table", d.get("table"), bd))
        if key[1]:
            groups.setdefault(key, []).append(e["exception_id"])
    for members in groups.values():
        for other in members[1:]:
            union(members[0], other)

    clusters: dict[str, list[dict]] = {}
    for e in excs:
        clusters.setdefault(find(e["exception_id"]), []).append(e)

    incidents = []
    for members in clusters.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda e: (e["created_at"], e["exception_id"]))
        fps = sorted(m["fingerprint"] for m in members)
        inc_id = "INC-" + hashlib.sha1("|".join(fps).encode()).hexdigest()[:6].upper()
        lead = max(members, key=lambda e: SEV_ORDER.get(e["severity"], 0))
        open_members = [m for m in members if m["state"] not in OPEN_STATES_EXCLUDED]
        kinds = {m["kind"] for m in members}
        incidents.append({
            "incident_id": inc_id,
            "title": lead["title"],
            "severity": lead["severity"],
            "status": "open" if open_members else "resolved",
            "open_count": len(open_members),
            "spans_data_and_ai": kinds == {"data", "agent"},
            "first_detected": members[0]["detected_at"],
            "members": [{
                "exception_id": m["exception_id"], "kind": m["kind"],
                "break_type": m["break_type"], "severity": m["severity"],
                "state": m["state"], "title": m["title"],
                "detected_at": m["detected_at"],
            } for m in members],
        })
    incidents.sort(key=lambda i: (i["status"] != "open",
                                  -SEV_ORDER.get(i["severity"], 0),
                                  i["first_detected"] or ""))
    return incidents
