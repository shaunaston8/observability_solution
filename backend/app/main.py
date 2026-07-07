"""RiskLens API - FastAPI app wiring the whole platform together."""
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import config, db, kpis
from ..agent_telemetry import evals, ingest, metrics as agent_metrics
from ..connectors import contracts as contracts_mod, onboarding, registry
from ..detection import engine as detection, sla as sla_mod
from ..diagnosis import worker
from ..replay import engine as replay
from ..reports import board_pack
from ..workflow import actions as actions_mod, chain_log, engine as wf, state_machine as sm


def bootstrap():
    db.init_db()
    if not config.BREAK_MANIFEST_PATH.exists():
        from ..generators.generate_data import generate
        generate()
    contracts_mod.sync_registry()
    registry.seed_core_connectors()
    ingest.ensure_agents()
    evals.generate_golden_sets()
    if db.state_get("sim_time") is None:
        db.state_set("sim_time", config.SIM_START)
        db.state_set("playing", "0")
        db.state_set("seconds_per_day", "5")


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()
    worker.start()
    replay.start_thread()
    yield


app = FastAPI(title="RiskLens", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])


def _sim() -> str:
    return db.state_get("sim_time", config.SIM_START)


# ------------------------------------------------------------------ replay

@app.get("/api/replay/state")
def replay_state():
    return replay.get_state()


@app.post("/api/replay/play")
def replay_play():
    replay.play()
    return replay.get_state()


@app.post("/api/replay/pause")
def replay_pause():
    replay.pause()
    return replay.get_state()


@app.post("/api/replay/speed")
def replay_speed(body: dict = Body(...)):
    replay.set_speed(float(body.get("seconds_per_day", 5)))
    return replay.get_state()


@app.post("/api/replay/jump")
def replay_jump():
    replay.jump_to_next_event()
    return replay.get_state()


@app.post("/api/replay/instant")
def replay_instant(body: dict = Body(default={})):
    replay.fast_forward(body.get("to_time"))
    return replay.get_state()


@app.post("/api/replay/reset")
def replay_reset():
    replay.reset()
    return replay.get_state()


# ------------------------------------------------------------------ health

@app.get("/api/health")
def health():
    return {"status": "ok", "sim_time": _sim()}


@app.get("/api/scorecards")
def scorecards():
    sim = _sim()
    return {"sim_time": sim, "kpis": kpis.kpi_summary(sim),
            "scorecards": kpis.scorecards(sim), "slas": sla_mod.sla_status(sim)}


@app.get("/api/domains/{domain}")
def domain_detail(domain: str):
    if domain not in {c["domain"] for c in kpis.scorecards(_sim())}:
        raise HTTPException(404, f"unknown domain: {domain}")
    return kpis.domain_detail(domain, _sim())


# -------------------------------------------------------------- exceptions

def _lineage(exc: dict, detail: dict) -> list[str]:
    if detail.get("lineage"):
        return detail["lineage"]
    table = detail.get("table", "")
    conn = db.q1("SELECT name FROM connectors WHERE target_table=?", (table,))
    consuming = [a["agent_id"] for a in db.q("SELECT agent_id FROM agents")
                 if db.q1("SELECT event_id FROM agent_telemetry WHERE agent_id=? "
                          "AND upstream_data_refs_json LIKE ?",
                          (a["agent_id"], f"%{table}%"))]
    chainv = [conn["name"] if conn else "unknown source", f"{table} (table)",
              "Credit Risk Daily Pack (report)"]
    if consuming:
        chainv.append(", ".join(consuming) + " (consuming agents)")
    return chainv


def _exception_row(e: dict, full: bool = False) -> dict:
    detail = db.jload(e["detail_json"], {}) or {}
    out = {k: e[k] for k in ("exception_id", "kind", "break_type", "severity",
                             "source", "title", "state", "fingerprint",
                             "created_at", "updated_at", "detected_at",
                             "resolved_at", "selected_action", "risk_tier",
                             "approver", "auto")}
    out["detail"] = detail
    out["approvals"] = db.jload(e.get("approvals_json"), []) or []
    approvals_cfg = config.load_gating_config().get("approvals", {}) or {}
    out["approvals_required"] = (approvals_cfg.get("required_by_tier", {}) or {}).get(e["risk_tier"], 1)
    if full:
        out["diagnosis"] = db.jload(e["diagnosis_json"])
        out["action_evaluation"] = db.jload(e["permitted_actions_json"])
        out["risk_score"] = db.jload(e["risk_score_json"])
        out["lineage"] = _lineage(e, detail)
        from . import lineage as lineage_mod
        out["lineage_graph"] = lineage_mod.build_graph(e, detail)
        up_fp = detail.get("upstream_exception_fingerprint")
        if up_fp:
            up = db.q1("SELECT exception_id FROM exceptions WHERE fingerprint=?", (up_fp,))
            out["upstream_exception_id"] = up["exception_id"] if up else None
        out["transitions"] = [
            {"ts": t["ts"], "event_type": t["event_type"], "actor": t["actor"],
             "payload": db.jload(t["payload_json"], {})}
            for t in db.q("SELECT * FROM remediation_log WHERE exception_id=? ORDER BY seq",
                          (e["exception_id"],))]
        rb_id = (out["diagnosis"] or {}).get("cited_runbook_id")
        if rb_id:
            from ..diagnosis.retrieval import runbook_by_id
            out["cited_runbook"] = runbook_by_id(rb_id)
    return out


@app.get("/api/exceptions")
def list_exceptions(state: str | None = None, kind: str | None = None,
                    severity: str | None = None, open_only: bool = False):
    sql, params = "SELECT * FROM exceptions WHERE 1=1", []
    if state:
        sql += " AND state=?"; params.append(state)
    if kind:
        sql += " AND kind=?"; params.append(kind)
    if severity:
        sql += " AND severity=?"; params.append(severity)
    if open_only:
        sql += " AND state NOT IN ('RESOLVED','REJECTED','SUPPRESSED')"
    sql += " ORDER BY created_at DESC, exception_id DESC"
    return [_exception_row(e) for e in db.q(sql, tuple(params))]


@app.get("/api/exceptions/{exception_id}")
def get_exception(exception_id: str):
    e = db.q1("SELECT * FROM exceptions WHERE exception_id=?", (exception_id,))
    if not e:
        raise HTTPException(404, "exception not found")
    return _exception_row(e, full=True)


@app.post("/api/exceptions/{exception_id}/approve")
def approve_exception(exception_id: str, body: dict = Body(default={})):
    try:
        ok = wf.approve(exception_id, body.get("approver", "demo.approver"), _sim())
    except (sm.IllegalTransition, ValueError) as e:
        raise HTTPException(409, str(e))
    return {"executed": ok is not None, "verified": ok,
            "pending_second_approval": ok is None,
            "exception": get_exception(exception_id)}


@app.post("/api/exceptions/{exception_id}/reject")
def reject_exception(exception_id: str, body: dict = Body(default={})):
    try:
        wf.reject(exception_id, body.get("actor", "demo.approver"),
                  body.get("reason", ""), _sim())
    except sm.IllegalTransition as e:
        raise HTTPException(409, str(e))
    return get_exception(exception_id)


@app.post("/api/exceptions/{exception_id}/suppress")
def suppress_exception(exception_id: str, body: dict = Body(default={})):
    try:
        wf.suppress(exception_id, body.get("actor", "demo.approver"),
                    body.get("reason", "false positive"), _sim())
    except sm.IllegalTransition as e:
        raise HTTPException(409, str(e))
    return get_exception(exception_id)


@app.post("/api/exceptions/{exception_id}/modify")
def modify_exception(exception_id: str, body: dict = Body(...)):
    try:
        wf.modify(exception_id, body["action_id"], body.get("actor", "demo.approver"), _sim())
    except (sm.IllegalTransition, ValueError, KeyError) as e:
        raise HTTPException(409, str(e))
    return get_exception(exception_id)


@app.get("/api/actions/catalogue")
def action_catalogue():
    return actions_mod.catalogue()


@app.get("/api/incidents")
def incidents():
    from ..workflow import incidents as incidents_mod
    return incidents_mod.build_incidents()


@app.get("/api/gating/config")
def gating_config():
    cfg = config.load_gating_config()
    return {"tiers": cfg["tiers"], "approvals": cfg.get("approvals", {})}


@app.post("/api/gating/simulate")
def gating_simulate(body: dict = Body(...)):
    from ..workflow import gating
    return gating.simulate(body.get("tiers", {}))


# --------------------------------------------------------- detection rules

@app.get("/api/rules")
def rules_list():
    from ..detection import user_rules
    builtin = []
    counts = {r["break_type"]: r for r in db.q(
        "SELECT break_type, COUNT(*) total, SUM(CASE WHEN state NOT IN "
        "('RESOLVED','REJECTED','SUPPRESSED') THEN 1 ELSE 0 END) open_n "
        "FROM exceptions GROUP BY break_type")}
    for r in config.load_detection_config()["rules"]:
        c = counts.get(r["break_type"], {})
        builtin.append({**r, "total_exceptions": c.get("total", 0) or 0,
                        "open_exceptions": c.get("open_n", 0) or 0})
    provisioned = db.q("SELECT * FROM provisioned_checks ORDER BY id")
    for p in provisioned:
        p["params"] = db.jload(p.pop("params_json"), {})
    from ..detection import anomaly
    return {"builtin": builtin, "provisioned": provisioned,
            "user": user_rules.list_rules(),
            "anomaly_monitors": anomaly.monitors_status(),
            "categories": user_rules.CHECK_TYPES_BY_CATEGORY}


@app.get("/api/rules/meta")
def rules_meta():
    from ..detection import user_rules
    return {"datasets": user_rules.rule_targets(),
            "categories": user_rules.CHECK_TYPES_BY_CATEGORY,
            "severities": list(user_rules.SEVERITIES)}


@app.post("/api/rules")
def rules_create(body: dict = Body(...)):
    from ..detection import user_rules
    clean, err = user_rules.validate(body)
    if err:
        raise HTTPException(422, err)
    return user_rules.create_rule(clean, body.get("created_by", "demo"))


@app.post("/api/rules/test")
def rules_test(body: dict = Body(...)):
    """Dry run: evaluate a rule definition against live data without saving
    or raising exceptions."""
    from ..detection import user_rules
    clean, err = user_rules.validate(body)
    if err:
        raise HTTPException(422, err)
    return user_rules.evaluate(clean["dataset"], clean["check_type"],
                               clean["params"], _sim())


@app.put("/api/rules/{rule_id}")
def rules_update(rule_id: int, body: dict = Body(...)):
    from ..detection import user_rules
    if not db.q1("SELECT rule_id FROM user_rules WHERE rule_id=?", (rule_id,)):
        raise HTTPException(404, "rule not found")
    if "enabled" in body:
        user_rules.set_enabled(rule_id, bool(body["enabled"]))
    return next(r for r in user_rules.list_rules() if r["rule_id"] == rule_id)


@app.delete("/api/rules/{rule_id}")
def rules_delete(rule_id: int):
    from ..detection import user_rules
    user_rules.delete_rule(rule_id)
    return {"deleted": True}


# ---------------------------------------------------------------- agents

@app.get("/api/agents")
def agents_overview():
    return agent_metrics.fleet_overview(_sim())


@app.get("/api/agents/{agent_id}")
def agent_detail(agent_id: str):
    d = agent_metrics.agent_detail(agent_id, _sim())
    if not d:
        raise HTTPException(404, "agent not found")
    return d


@app.post("/api/agents/{agent_id}/evals")
def run_agent_evals(agent_id: str):
    try:
        return evals.run_evals(agent_id, _sim())
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/api/v1/agent-telemetry")
def telemetry_ingest(event: dict = Body(...)):
    try:
        return ingest.ingest_event(event)
    except ValueError as e:
        raise HTTPException(422, str(e))


# ------------------------------------------------------- remediation log

@app.get("/api/remediation-log")
def remediation_log(limit: int = 300):
    return {"entries": chain_log.entries(limit), "chain": chain_log.verify()}


@app.get("/api/remediation-log/verify")
def remediation_log_verify():
    return chain_log.verify()


# ------------------------------------------------------------ connectors

@app.get("/api/connectors")
def connectors_list():
    rows = db.q("SELECT * FROM connectors ORDER BY created_at, connector_id")
    for r in rows:
        r["config"] = db.jload(r.pop("config_json"), {})
    staged = db.q("SELECT * FROM staged_batches WHERE ingested=0")
    return {"connectors": rows, "staged_batches": staged}


@app.post("/api/connectors/infer-schema")
def connectors_infer(body: dict = Body(default={})):
    file_path = body.get("file_path") or str(config.HOLDBACK_DIR / "limits_covenants.csv")
    try:
        return onboarding.infer_schema(file_path)
    except FileNotFoundError:
        raise HTTPException(404, f"file not found: {file_path}")


@app.post("/api/connectors/onboard")
def connectors_onboard(body: dict = Body(...)):
    file_path = body.get("file_path") or str(config.HOLDBACK_DIR / "limits_covenants.csv")
    inferred = onboarding.infer_schema(file_path)
    result = onboarding.provision_dataset(
        body.get("dataset", "limits_covenants"),
        body.get("domain", "Limits & Covenants"), file_path, inferred, _sim())
    return result


@app.get("/api/contracts")
def contracts_list():
    return contracts_mod.all_contracts()


@app.get("/source-api/creditmaster/{table}")
def source_api(table: str, since: str = Query("0000"), until: str = Query("9999")):
    """The simulated CreditMaster source-system REST API."""
    from ..connectors.rest_api import source_api_query
    try:
        return source_api_query(table, since, until)
    except ValueError as e:
        raise HTTPException(404, str(e))


# ---------------------------------------------------- views & reporting

@app.get("/api/views")
def saved_views(user: str = "demo", view: str | None = None):
    sql, params = "SELECT * FROM saved_views WHERE user=?", [user]
    if view:
        sql += " AND view=?"; params.append(view)
    rows = db.q(sql + " ORDER BY name", tuple(params))
    for r in rows:
        r["config"] = db.jload(r.pop("config_json"), {})
    return rows


@app.post("/api/views")
def save_view(body: dict = Body(...)):
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO saved_views(user,view,name,config_json,created_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(user,view,name) DO UPDATE SET config_json=excluded.config_json",
            (body.get("user", "demo"), body["view"], body["name"],
             db.jdump(body.get("config", {})),
             datetime.now(timezone.utc).isoformat()))
    return {"saved": True}


@app.delete("/api/views/{view_id}")
def delete_view(view_id: int):
    with db.tx() as conn:
        conn.execute("DELETE FROM saved_views WHERE id=?", (view_id,))
    return {"deleted": True}


@app.get("/api/scorecard-config")
def get_scorecard_config(user: str = "demo"):
    row = db.q1("SELECT config_json FROM scorecard_config WHERE user=?", (user,))
    return db.jload(row["config_json"], {}) if row else {}


@app.put("/api/scorecard-config")
def put_scorecard_config(body: dict = Body(...)):
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO scorecard_config(user,config_json) VALUES(?,?) "
            "ON CONFLICT(user) DO UPDATE SET config_json=excluded.config_json",
            (body.get("user", "demo"), db.jdump(body.get("config", {}))))
    return {"saved": True}


@app.post("/api/reports/board-pack")
def make_board_pack():
    return board_pack.generate(_sim(), scheduled=False)


@app.get("/api/reports")
def reports_archive():
    return db.q("SELECT * FROM reports_archive ORDER BY id DESC LIMIT 50")


@app.get("/api/reports/file/{filename}")
def report_file(filename: str):
    path = config.REPORTS_DIR / filename
    if not path.exists() or path.parent != config.REPORTS_DIR:
        raise HTTPException(404, "report not found")
    return FileResponse(path, media_type="text/html")


# ------------------------------------------------------------- user guide

GUIDE_DIR = config.ROOT / "docs" / "user_guide"


@app.get("/guide")
@app.get("/guide/")
def guide_index():
    return FileResponse(GUIDE_DIR / "index.html", media_type="text/html")


@app.get("/guide/{page}")
def guide_page(page: str):
    path = (GUIDE_DIR / page).resolve()
    if path.parent != GUIDE_DIR.resolve() or not path.exists():
        raise HTTPException(404, "guide page not found")
    media = "text/css" if page.endswith(".css") else "text/html"
    return FileResponse(path, media_type=media)


# ----------------------------------------------------------- meta / demo

@app.get("/api/manifest")
def manifest():
    with open(config.BREAK_MANIFEST_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


@app.get("/api/coverage")
def coverage():
    return detection.coverage_report()


@app.get("/api/runbooks")
def runbooks():
    with open(config.RUNBOOKS_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


@app.get("/api/tasks")
def tasks():
    return db.q("SELECT * FROM tasks ORDER BY task_id DESC LIMIT 100")


@app.get("/api/publications")
def publications():
    return db.q("SELECT * FROM publications ORDER BY id DESC LIMIT 50")
