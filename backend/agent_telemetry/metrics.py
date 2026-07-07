"""Agent fleet metrics: success/failure/escalation rates, human override
rate, confidence calibration, output drift vs the system of record, latency
percentiles, token burn, cost per day, guardrail violations - and the
detectors that raise agent degradation into the unified exceptions feed."""
from ..app import config, db
from . import fleet

TERMINAL_STATES = ("RESOLVED", "REJECTED", "SUPPRESSED")


def _pct(rows, p):
    vals = sorted(r["latency_ms"] or 0 for r in rows)
    if not vals:
        return 0
    return vals[min(len(vals) - 1, int(len(vals) * p))]


def drift_indicator(agent_id: str) -> dict:
    """Latest output vs the booked system-of-record baseline for the same
    snapshot; plus rolling history for trend display."""
    runs = db.q("SELECT timestamp, output_metric FROM agent_telemetry "
                "WHERE agent_id=? AND output_metric IS NOT NULL "
                "ORDER BY timestamp DESC LIMIT 10", (agent_id,))
    if not runs:
        return {"drifting": False, "mismatch_pct": 0.0, "history": []}
    history = []
    for r in reversed(runs):
        snap = db.scalar("SELECT MAX(snapshot_date) FROM exposures_daily WHERE snapshot_date<=?",
                         (r["timestamp"][:10],))
        booked = fleet.booked_portfolio_rwa(snap) if snap else 0
        mismatch = abs(r["output_metric"] - booked) / booked if booked else 0
        history.append({"timestamp": r["timestamp"], "agent_output": r["output_metric"],
                        "booked_baseline": booked, "mismatch_pct": round(mismatch * 100, 2)})
    latest = history[-1]
    return {"drifting": latest["mismatch_pct"] > 5.0,
            "mismatch_pct": latest["mismatch_pct"], "history": history}


def calibration(agent_id: str) -> dict:
    rows = db.q("SELECT confidence, outcome, human_override FROM agent_telemetry "
                "WHERE agent_id=? AND confidence IS NOT NULL", (agent_id,))
    bins = []
    for lo in [0.5, 0.6, 0.7, 0.8, 0.9]:
        hi = lo + 0.1
        sample = [r for r in rows if lo <= r["confidence"] < hi + (0.001 if hi >= 1 else 0)]
        if not sample:
            continue
        observed = sum(1 for r in sample if r["outcome"] == "success"
                       and not r["human_override"]) / len(sample)
        stated = sum(r["confidence"] for r in sample) / len(sample)
        bins.append({"bin": f"{lo:.1f}-{hi:.1f}", "stated": round(stated, 3),
                     "observed": round(observed, 3), "count": len(sample),
                     "gap": round(stated - observed, 3)})
    overconfident = any(b["gap"] > 0.2 and b["count"] >= 6 for b in bins)
    return {"bins": bins, "overconfident": overconfident}


def _day_rates(agent_id: str) -> list[dict]:
    return db.q("""
        SELECT substr(timestamp,1,10) AS day, COUNT(*) AS runs,
               AVG(CASE WHEN outcome='success' THEN 1.0 ELSE 0 END) AS success_rate,
               AVG(CASE WHEN outcome='failure' THEN 1.0 ELSE 0 END) AS failure_rate,
               AVG(CASE WHEN outcome='escalated' THEN 1.0 ELSE 0 END) AS escalation_rate,
               AVG(CASE WHEN human_override=1 THEN 1.0 ELSE 0 END) AS override_rate,
               SUM(cost_estimate) AS cost, SUM(input_tokens+output_tokens) AS tokens
        FROM agent_telemetry WHERE agent_id=? GROUP BY day ORDER BY day""", (agent_id,))


def fleet_overview(sim_time: str) -> list[dict]:
    agents = db.q("SELECT * FROM agents ORDER BY agent_id")
    out = []
    today = sim_time[:10]
    for a in agents:
        rows = db.q("SELECT * FROM agent_telemetry WHERE agent_id=?", (a["agent_id"],))
        if not rows and a["agent_id"] not in ("diagnosis-agent",):
            pass
        n = len(rows)
        success = sum(1 for r in rows if r["outcome"] == "success")
        overrides = sum(1 for r in rows if r["human_override"])
        cost_today = sum(r["cost_estimate"] or 0 for r in rows
                         if (r["timestamp"] or "").startswith(today))
        guardrails = sum(len(db.jload(r["guardrail_events_json"], [])) for r in rows)
        drift = drift_indicator(a["agent_id"]) if a["agent_id"] == "rwa-calc-agent" else None
        last_eval = db.q1("SELECT pass_rate FROM eval_results WHERE agent_id=? "
                          "ORDER BY id DESC LIMIT 1", (a["agent_id"],))
        open_exc = db.scalar(
            "SELECT COUNT(*) FROM exceptions WHERE kind='agent' AND source=? "
            f"AND state NOT IN {TERMINAL_STATES}", (a["agent_id"],))
        health = "healthy"
        if a["status"] == "paused":
            health = "paused"
        elif (drift and drift["drifting"]) or open_exc:
            health = "degraded"
        out.append({
            "agent_id": a["agent_id"], "agent_name": a["agent_name"],
            "status": a["status"], "description": a["description"], "health": health,
            "runs": n, "success_rate": round(success / n, 3) if n else None,
            "override_rate": round(overrides / n, 3) if n else None,
            "cost_today": round(cost_today, 4),
            "guardrail_events": guardrails,
            "drift": ({"drifting": drift["drifting"], "mismatch_pct": drift["mismatch_pct"]}
                      if drift else None),
            "eval_pass_rate": last_eval["pass_rate"] if last_eval else None,
            "open_exceptions": open_exc,
            "latency_p50": _pct(rows, 0.5), "latency_p95": _pct(rows, 0.95),
        })
    return out


def agent_detail(agent_id: str, sim_time: str) -> dict:
    a = db.q1("SELECT * FROM agents WHERE agent_id=?", (agent_id,))
    if not a:
        return {}
    rows = db.q("SELECT * FROM agent_telemetry WHERE agent_id=? ORDER BY timestamp DESC LIMIT 25",
                (agent_id,))
    recent = []
    for r in rows:
        recent.append({**{k: r[k] for k in ("event_id", "run_id", "task_type", "timestamp",
                                            "latency_ms", "input_tokens", "output_tokens",
                                            "cost_estimate", "confidence", "outcome",
                                            "human_override", "error", "output_metric", "model")},
                       "guardrail_events": db.jload(r["guardrail_events_json"], []),
                       "upstream_data_refs": db.jload(r["upstream_data_refs_json"], [])})
    guardrail_events = []
    for r in db.q("SELECT timestamp, guardrail_events_json FROM agent_telemetry "
                  "WHERE agent_id=? AND guardrail_events_json NOT IN ('[]','null') "
                  "ORDER BY timestamp DESC LIMIT 20", (agent_id,)):
        for ev in db.jload(r["guardrail_events_json"], []):
            guardrail_events.append({"timestamp": r["timestamp"], **ev})
    upstream = sorted({ref for r in rows
                       for ref in db.jload(r["upstream_data_refs_json"], [])})
    evals = db.q("SELECT run_at, pass_rate FROM eval_results WHERE agent_id=? "
                 "ORDER BY id DESC LIMIT 10", (agent_id,))
    return {
        **{k: a[k] for k in ("agent_id", "agent_name", "status", "description")},
        "daily": _day_rates(agent_id),
        "calibration": calibration(agent_id),
        "drift": drift_indicator(agent_id) if agent_id == "rwa-calc-agent" else None,
        "recent_runs": recent, "guardrail_events": guardrail_events,
        "upstream_data_refs": upstream, "eval_history": evals,
    }


# ------------------------------------------------- unified exception feed

def _rule(rule_id):
    return next(r for r in config.load_detection_config()["rules"]
                if r["rule_id"] == rule_id)


def _linked_upstream_fingerprint(refs: list[str]) -> str | None:
    """Lineage join: an open data exception on any table the agent consumes."""
    if not refs:
        return None
    rows = db.q(
        f"SELECT fingerprint, detail_json, severity FROM exceptions WHERE kind='data' "
        f"AND state NOT IN {TERMINAL_STATES}")
    best, best_sev = None, -1
    order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    for r in rows:
        detail = db.jload(r["detail_json"], {}) or {}
        if detail.get("table") in refs and order.get(r["severity"], 0) > best_sev:
            best, best_sev = r["fingerprint"], order.get(r["severity"], 0)
    return best


def detect_agent_exceptions(sim_time: str) -> list[dict]:
    candidates = []
    cfg = config.load_detection_config()["rules"]

    # output drift
    rule = _rule("agent_output_drift")
    for agent_id in rule["params"]["metric_agents"]:
        d = drift_indicator(agent_id)
        if d["drifting"]:
            latest = d["history"][-1]
            refs = ["exposures_daily", "facilities", "obligors", "ratings_history"]
            upstream_fp = _linked_upstream_fingerprint(refs)
            candidates.append({
                "fingerprint": f"agent_output_drift|{agent_id}",
                "break_type": "agent_output_drift", "severity": rule["severity"],
                "kind": "agent", "source": agent_id,
                "title": f"{agent_id} output drift: computed RWA diverges "
                         f"{latest['mismatch_pct']:.1f}% from the risk system of record",
                "detail": {"agent_id": agent_id, "table": "agent_telemetry",
                           "records": [latest["timestamp"]],
                           "drift_pct": latest["mismatch_pct"],
                           "agent_output": latest["agent_output"],
                           "booked_baseline": latest["booked_baseline"],
                           "upstream_data_refs": refs,
                           "upstream_exception_fingerprint": upstream_fp,
                           "business_date": latest["timestamp"][:10],
                           "financial_amount": 0, "feeds_regulatory_report": True,
                           "lineage": ["CreditWatch (source system)",
                                       "ratings_history / obligors (tables)",
                                       "RWA aggregation (calc)",
                                       "Credit Risk Daily Pack (report)",
                                       f"{agent_id} (consuming agent)"]},
            })

    # calibration breach
    rule = _rule("agent_calibration_breach")
    for a in db.q("SELECT agent_id FROM agents"):
        cal = calibration(a["agent_id"])
        bad = [b for b in cal["bins"] if b["gap"] > rule["params"]["max_gap"]
               and b["count"] >= rule["params"]["min_bin_count"]]
        if bad:
            candidates.append({
                "fingerprint": f"agent_calibration_breach|{a['agent_id']}",
                "break_type": "agent_calibration_breach", "severity": rule["severity"],
                "kind": "agent", "source": a["agent_id"],
                "title": f"{a['agent_id']} overconfident: stated confidence exceeds observed "
                         f"success by {max(b['gap'] for b in bad):.0%} in {len(bad)} bin(s)",
                "detail": {"agent_id": a["agent_id"], "table": "agent_telemetry",
                           "records": [b["bin"] for b in bad], "bins": bad,
                           "business_date": sim_time[:10],
                           "financial_amount": 0, "feeds_regulatory_report": False},
            })

    # override-rate spike
    rule = _rule("agent_override_spike")
    p = rule["params"]
    for a in db.q("SELECT agent_id FROM agents"):
        rows = db.q("SELECT substr(timestamp,1,10) AS day, human_override "
                    "FROM agent_telemetry WHERE agent_id=? ORDER BY day", (a["agent_id"],))
        days = sorted({r["day"] for r in rows})
        if len(days) < p["window_days"] + 2:
            continue
        recent_days = days[-p["window_days"]:]
        base_days = days[-(p["window_days"] + p["baseline_days"]):-p["window_days"]]
        rec = [r for r in rows if r["day"] in recent_days]
        base = [r for r in rows if r["day"] in base_days]
        if not rec or not base:
            continue
        rate_now = sum(r["human_override"] for r in rec) / len(rec)
        rate_base = max(sum(r["human_override"] for r in base) / len(base), 0.01)
        n_over = sum(r["human_override"] for r in rec)
        if rate_now / rate_base >= p["spike_ratio"] and n_over >= p["min_overrides"]:
            candidates.append({
                "fingerprint": f"agent_override_spike|{a['agent_id']}",
                "break_type": "agent_override_spike", "severity": rule["severity"],
                "kind": "agent", "source": a["agent_id"],
                "title": f"{a['agent_id']} human override rate spiked to {rate_now:.0%} "
                         f"(baseline {rate_base:.0%}) - eroding trust signal",
                "detail": {"agent_id": a["agent_id"], "table": "agent_telemetry",
                           "records": recent_days, "override_rate_now": round(rate_now, 3),
                           "override_rate_baseline": round(rate_base, 3),
                           "business_date": sim_time[:10],
                           "financial_amount": 0, "feeds_regulatory_report": False},
            })

    # guardrail cluster
    rule = _rule("agent_guardrail_cluster")
    for a in db.q("SELECT agent_id FROM agents"):
        rows = db.q("SELECT substr(timestamp,1,10) AS day, guardrail_events_json "
                    "FROM agent_telemetry WHERE agent_id=? AND "
                    "guardrail_events_json NOT IN ('[]','null')", (a["agent_id"],))
        by_day: dict[str, list] = {}
        for r in rows:
            evs = [e for e in db.jload(r["guardrail_events_json"], [])
                   if e.get("type") == "masked_field_access_attempt"]
            if evs:
                by_day.setdefault(r["day"], []).extend(evs)
        for day, evs in sorted(by_day.items()):
            if len(evs) >= rule["params"]["min_events"]:
                candidates.append({
                    "fingerprint": f"agent_guardrail_cluster|{a['agent_id']}|{day}",
                    "break_type": "agent_guardrail_cluster", "severity": rule["severity"],
                    "kind": "agent", "source": a["agent_id"],
                    "title": f"{a['agent_id']}: {len(evs)} guardrail violations "
                             f"(masked-field access attempts) on {day}",
                    "detail": {"agent_id": a["agent_id"], "table": "agent_telemetry",
                               "records": [e.get("detail", "") for e in evs][:10],
                               "guardrail_type": "masked_field_access_attempt",
                               "business_date": day,
                               "financial_amount": 0, "feeds_regulatory_report": True},
                })
    return candidates
