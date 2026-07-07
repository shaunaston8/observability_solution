"""LLM diagnosis with constrained action selection.

Flow: exception -> mask -> retrieve top-2 runbooks -> single Anthropic API
call whose prompt includes the PERMITTED action set only -> structured JSON
validated against the permitted set (out-of-catalogue/blocked selections are
rejected, retried once, then fall back to none_recommend_manual with the raw
suggestion logged). Every successful diagnosis is cached by exception
fingerprint in its own SQLite file (survives demo resets): cached results are
instant re-display AND the automatic fallback if the API is unreachable.
The diagnosis agent publishes its own telemetry into the same platform."""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from ..app import config, db
from . import masking, retrieval

CACHE_DB = config.DATA_DIR / "diagnosis_cache.db"
_cache_lock = threading.Lock()

# Test/demo hook: set to a callable(payload)->dict to bypass the live API.
llm_responder = None

SEV_LLM = {"high": True, "critical": True}


def _cache_conn():
    conn = sqlite3.connect(CACHE_DB)
    conn.execute("CREATE TABLE IF NOT EXISTS diagnosis_cache("
                 "fingerprint TEXT PRIMARY KEY, response_json TEXT, "
                 "created_at TEXT, source TEXT)")
    return conn


def cache_get(fingerprint: str) -> dict | None:
    with _cache_lock:
        conn = _cache_conn()
        try:
            row = conn.execute("SELECT response_json FROM diagnosis_cache WHERE fingerprint=?",
                               (fingerprint,)).fetchone()
            return json.loads(row[0]) if row else None
        finally:
            conn.close()


def cache_put(fingerprint: str, response: dict):
    with _cache_lock:
        conn = _cache_conn()
        try:
            conn.execute("INSERT OR REPLACE INTO diagnosis_cache VALUES(?,?,?,?)",
                         (fingerprint, json.dumps(response, sort_keys=True),
                          datetime.now(timezone.utc).isoformat(),
                          response.get("source", "llm")))
            conn.commit()
        finally:
            conn.close()


def build_llm_payload(exc: dict, masked: dict, runbooks: list[dict],
                      permitted_actions: list[dict]) -> dict:
    """Builds the exact request sent to the Anthropic API. Tests assert that
    no raw obligor names appear anywhere in this payload."""
    actions_block = "\n".join(
        f"- {a['action_id']}: {a['name']} - {a['description']}"
        for a in permitted_actions) or "- (no actions currently permitted)"
    runbook_block = "\n\n".join(
        f"[{r['runbook_id']}] symptom: {r['symptom']}\nlikely cause: {r['likely_cause']}\n"
        f"past resolution: {r['past_resolution']}\naffected systems: {', '.join(r['affected_systems'])}"
        for r in runbooks)
    allowed_ids = [a["action_id"] for a in permitted_actions] + ["none_recommend_manual"]
    schema = {
        "type": "object",
        "properties": {
            "root_cause": {"type": "string",
                           "description": "Plain-language root cause for a risk manager"},
            "cited_runbook_id": {"type": "string",
                                 "enum": [r["runbook_id"] for r in runbooks]},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "selected_action_id": {"type": "string", "enum": allowed_ids},
            "rationale": {"type": "string"},
        },
        "required": ["root_cause", "cited_runbook_id", "confidence",
                     "selected_action_id", "rationale"],
        "additionalProperties": False,
    }
    system = (
        "You are the RiskLens diagnosis engine for a bank's credit-risk data and "
        "AI observability platform. You diagnose data-quality breaks and AI-agent "
        "degradation. You NEVER invent remediation actions: you may only select "
        "from the permitted action set provided (these are pre-defined catalogue "
        "actions whose preconditions passed against live data state), or return "
        "none_recommend_manual. If the runbook's recommended remediation is not "
        "in the permitted set (its preconditions are currently blocked), return "
        "none_recommend_manual rather than selecting a more disruptive action - "
        "the platform re-evaluates preconditions as data state changes. Party "
        "names are pseudonymised and amounts bucketed before reaching you; do "
        "not speculate about identities.")
    user = (
        f"EXCEPTION\ntype: {exc['break_type']}\nseverity: {exc['severity']}\n"
        f"title: {masked.get('_title', '')}\ncontext: {json.dumps({k: v for k, v in masked.items() if k != '_title'}, sort_keys=True, default=str)}\n\n"
        f"RELEVANT RUNBOOK ENTRIES (retrieved):\n{runbook_block}\n\n"
        f"PERMITTED ACTION SET (choose selected_action_id from these only, or "
        f"none_recommend_manual):\n{actions_block}\n\n"
        "Diagnose the root cause in plain language, cite the single most relevant "
        "runbook entry, state your confidence, and select the remediation action.")
    return {"system": system, "user": user, "schema": schema,
            "allowed_ids": allowed_ids, "model": config.ANTHROPIC_MODEL}


def call_llm(payload: dict, retry_note: str | None = None) -> dict:
    """One Anthropic Messages API call with structured JSON output."""
    if llm_responder is not None:
        return llm_responder(payload)
    import anthropic
    client = anthropic.Anthropic()
    user = payload["user"] + (f"\n\nNOTE: {retry_note}" if retry_note else "")
    response = client.messages.create(
        model=payload["model"],
        max_tokens=1024,
        system=payload["system"],
        messages=[{"role": "user", "content": user}],
        output_config={"format": {"type": "json_schema", "schema": payload["schema"]}},
    )
    text = next(b.text for b in response.content if b.type == "text")
    parsed = json.loads(text)
    parsed["_usage"] = {"input_tokens": response.usage.input_tokens,
                        "output_tokens": response.usage.output_tokens}
    return parsed


def validate_selection(parsed: dict, permitted_ids: list[str]) -> tuple[bool, str]:
    sel = parsed.get("selected_action_id")
    if sel == "none_recommend_manual":
        return True, ""
    if sel not in permitted_ids:
        return False, (f"'{sel}' is not in the permitted action set "
                       f"{permitted_ids} - it is out-of-catalogue or blocked by preconditions")
    return True, ""


def rule_based(exc: dict, evaluation: dict, runbooks: list[dict],
               mask_log: list, reason: str) -> dict:
    """Same engine, deterministic path: cites the top retrieved runbook and
    selects the preferred permitted action. Used below the LLM severity
    threshold and as the clearly-labelled fallback when the API is unreachable."""
    from ..workflow.actions import preferred_permitted
    top = runbooks[0] if runbooks else {}
    pick = preferred_permitted(exc["break_type"], evaluation.get("permitted", []))
    return {
        "root_cause": top.get("likely_cause", "No matching runbook entry."),
        "cited_runbook_id": top.get("runbook_id"),
        "confidence": "medium" if runbooks else "low",
        "selected_action_id": pick or "none_recommend_manual",
        "rationale": top.get("past_resolution", ""),
        "source": reason, "data_minimised": True, "mask_log": mask_log,
        "retrieved": [r["runbook_id"] for r in runbooks],
    }


def diagnose(exc: dict, evaluation: dict) -> dict:
    fingerprint = exc["fingerprint"]
    permitted_ids = evaluation.get("permitted", [])

    cached = cache_get(fingerprint)
    if cached:
        out = dict(cached)
        out["cache_hit"] = True
        # a cached selection may have been permitted then but blocked now
        sel = out.get("selected_action_id")
        if sel and sel != "none_recommend_manual" and sel not in permitted_ids:
            out["selected_action_id"] = "none_recommend_manual"
            out["revalidation_note"] = f"cached selection {sel} no longer permitted"
        return out

    detail = db.jload(exc.get("detail_json"), {}) or {}
    masked, mask_log = masking.mask_exception(exc, detail)
    runbooks = retrieval.retrieve(exc, detail, top_k=2)

    from sdk.risklens_agent import observe_run
    from ..agent_telemetry.ingest import ingest_event

    use_llm = (SEV_LLM.get(exc["severity"], False)
               and (config.anthropic_api_key() or llm_responder))
    if not use_llm:
        # same engine, deterministic path - still self-observed telemetry
        with observe_run(agent_id="diagnosis-agent",
                         agent_name="RiskLens Diagnosis Agent",
                         agent_version="1.0.0", model="deterministic-rules",
                         task_type="exception_diagnosis",
                         transport=ingest_event) as run:
            run.timestamp = db.state_get("sim_time")
            run.upstream_data_refs = [detail.get("table", exc.get("source", ""))]
            result = rule_based(exc, evaluation, runbooks, mask_log, "rule_based")
            run.confidence = {"high": 0.9, "medium": 0.7, "low": 0.5}.get(
                result.get("confidence"), 0.6)
        # only live-LLM results are cached: the cache is for instant re-display
        # and API-outage fallback; rule-based output is cheap to recompute
        return result

    payload = build_llm_payload(
        exc, masked, runbooks,
        [e for e in (evaluation.get("evaluations") or []) if e["permitted"]])
    from sdk.risklens_agent import observe_run
    from ..agent_telemetry.ingest import ingest_event
    try:
        with observe_run(agent_id="diagnosis-agent",
                         agent_name="RiskLens Diagnosis Agent",
                         agent_version="1.0.0", model=config.ANTHROPIC_MODEL,
                         task_type="exception_diagnosis",
                         transport=ingest_event) as run:
            run.timestamp = db.state_get("sim_time")
            run.upstream_data_refs = [detail.get("table", exc.get("source", ""))]
            parsed = call_llm(payload)
            ok, why = validate_selection(parsed, permitted_ids)
            raw_rejected = None
            if not ok:
                raw_rejected = parsed.get("selected_action_id")
                parsed = call_llm(payload, retry_note=f"Your previous selection was rejected: {why}. "
                                                      "Select strictly from the permitted set.")
                ok, why = validate_selection(parsed, permitted_ids)
                if not ok:
                    raw_rejected = parsed.get("selected_action_id")
                    parsed["selected_action_id"] = "none_recommend_manual"
            usage = parsed.pop("_usage", {})
            run.input_tokens = usage.get("input_tokens", 0)
            run.output_tokens = usage.get("output_tokens", 0)
            run.cost_estimate = round(usage.get("input_tokens", 0) * 3e-6
                                      + usage.get("output_tokens", 0) * 15e-6, 6)
            run.confidence = {"high": 0.9, "medium": 0.7, "low": 0.5}.get(
                parsed.get("confidence"), 0.6)
            result = {**parsed, "source": "llm", "data_minimised": True,
                      "mask_log": mask_log,
                      "retrieved": [r["runbook_id"] for r in runbooks]}
            if raw_rejected:
                result["raw_rejected_suggestion"] = raw_rejected
            cache_put(fingerprint, result)
            return result
    except Exception as e:
        # never let an API failure break the flow: cached (handled above) or
        # clearly-labelled rule-based explanation
        result = rule_based(exc, evaluation, runbooks, mask_log, "rule_based_fallback")
        result["fallback_reason"] = str(e)[:200]
        return result
