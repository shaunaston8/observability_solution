"""Telemetry ingestion API (service layer for POST /api/v1/agent-telemetry).
External agents publish OpenTelemetry-inspired events into the same platform
that watches the data - including the platform's own diagnosis agent."""
from ..app import db

AGENT_META = {
    "rwa-calc-agent": ("RWA Calculation Agent",
                       "Computes portfolio RWA from exposures + latest ratings. Consumes obligors, ratings_history, exposures_daily."),
    "gl-recon-agent": ("GL Reconciliation Agent",
                       "Auto-matches GL vs risk-system breaks and drafts adjustment candidates."),
    "report-narrative-agent": ("Report Narrative Agent",
                               "Drafts risk commentary for the Credit Risk Daily Pack under masking guardrails."),
    "diagnosis-agent": ("RiskLens Diagnosis Agent",
                        "The platform's own diagnosis engine - the observability platform is itself observed."),
}


def ensure_agents():
    with db.tx() as conn:
        for aid, (name, desc) in AGENT_META.items():
            conn.execute(
                "INSERT OR IGNORE INTO agents(agent_id,agent_name,status,description) VALUES(?,?,?,?)",
                (aid, name, "active", desc))


def ingest_event(event: dict) -> dict:
    required = ["event_id", "agent_id", "agent_name", "timestamp", "outcome"]
    missing = [f for f in required if not event.get(f)]
    if missing:
        raise ValueError(f"telemetry event missing fields: {missing}")
    with db.tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO agents(agent_id,agent_name,status,description) VALUES(?,?,?,?)",
            (event["agent_id"], event["agent_name"], "active",
             AGENT_META.get(event["agent_id"], ("", ""))[1]))
        conn.execute(
            "INSERT OR REPLACE INTO agent_telemetry(event_id,agent_id,agent_name,agent_version,"
            "model,task_type,run_id,timestamp,latency_ms,input_tokens,output_tokens,"
            "cost_estimate,confidence,outcome,human_override,guardrail_events_json,"
            "upstream_data_refs_json,error,output_metric) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (event["event_id"], event["agent_id"], event["agent_name"],
             event.get("agent_version"), event.get("model"), event.get("task_type"),
             event.get("run_id"), event["timestamp"], event.get("latency_ms", 0),
             event.get("input_tokens", 0), event.get("output_tokens", 0),
             event.get("cost_estimate", 0.0), event.get("confidence"),
             event["outcome"], 1 if event.get("human_override") else 0,
             db.jdump(event.get("guardrail_events", [])),
             db.jdump(event.get("upstream_data_refs", [])),
             event.get("error"), event.get("output_metric")))
    return {"status": "accepted", "event_id": event["event_id"]}
