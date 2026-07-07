"""RiskLens acceptance tests (spec section 12). Ordered: the suite replays the
timeline once and asserts each capability along the way."""
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from backend.app import config, db
from backend.agent_telemetry import evals, metrics
from backend.connectors import onboarding
from backend.detection import engine as detection
from backend.diagnosis import diagnose, masking, retrieval
from backend.generators.generate_data import generate
from backend.replay import engine as replay
from backend.workflow import (actions, chain_log, engine as wf, executors,
                              gating, state_machine as sm)

MANIFEST_TYPES = {"late_feed", "orphaned_exposure", "rating_staleness",
                  "collateral_valuation_gap", "gl_recon_break",
                  "duplicate_exposures", "schema_drift", "timezone_inconsistency"}


# ------------------------------------------------------------------- data

def test_01_manifest_has_all_eight_break_types():
    with open(config.BREAK_MANIFEST_PATH, encoding="utf-8") as fh:
        manifest = json.load(fh)
    types = {b["break_type"] for b in manifest["breaks"]}
    assert types == MANIFEST_TYPES
    for b in manifest["breaks"]:
        assert b["record_ids"], f"{b['break_id']} has no record ids"
        assert b["loaded_at"], f"{b['break_id']} has no timing"


def _hash_tree(d: Path) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(d.rglob("*")) if p.is_file() and p.suffix != ".db"}


def test_02_seed42_regeneration_byte_identical(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate(data_dir=a, contracts_dir=a / "contracts")
    generate(data_dir=b, contracts_dir=b / "contracts")
    assert _hash_tree(a) == _hash_tree(b)
    # and matches the checked-in generation
    live = _hash_tree(config.FILE_DROP_DIR)
    fresh = _hash_tree(a / "file_drop")
    assert live == fresh


# ------------------------------------------------ baseline & connectors

def test_03_clean_baseline_zero_exceptions():
    replay.reset()
    replay.fast_forward("2026-06-02T09:00:00")  # baseline loaded, first break not yet landed
    assert db.scalar("SELECT COUNT(*) FROM exceptions") == 0
    # all core datasets arrived through registered connectors (none hardwired)
    assert db.scalar("SELECT COUNT(*) FROM obligors") == 2000
    assert db.scalar("SELECT COUNT(*) FROM facilities") == 8000
    assert db.scalar("SELECT COUNT(*) FROM exposures_daily") > 0
    assert db.scalar("SELECT COUNT(*) FROM gl_reconciliation") > 0
    synced = db.q("SELECT connector_id FROM connectors WHERE last_sync IS NOT NULL")
    assert len(synced) >= 6


def test_04_referential_integrity_outside_injected_breaks():
    orphans = db.q(
        "SELECT DISTINCT e.facility_id FROM exposures_daily e LEFT JOIN facilities f "
        "ON e.facility_id=f.facility_id WHERE f.facility_id IS NULL")
    assert orphans == []  # day-4 orphan break not yet loaded at this sim time
    bad_fac = db.scalar(
        "SELECT COUNT(*) FROM facilities f LEFT JOIN obligors o ON f.obligor_id=o.obligor_id "
        "WHERE o.obligor_id IS NULL")
    assert bad_fac == 0


# ------------------------------------------------------ full timeline

def test_05_full_timeline_detects_every_manifest_break():
    replay.fast_forward()
    detected = {r["break_type"] for r in db.q("SELECT DISTINCT break_type FROM exceptions")}
    assert MANIFEST_TYPES <= detected
    cov = detection.coverage_report()
    assert cov["all_covered"] and cov["all_detected"]


def test_06_schema_drift_raised_as_contract_violation():
    e = db.q1("SELECT * FROM exceptions WHERE break_type='schema_drift'")
    detail = db.jload(e["detail_json"])
    diff = detail["contract_diff"]
    assert diff["missing"] == ["drawn_amount"]
    assert diff["unexpected"] == ["drawn_amt"]
    assert diff["contract_version"] == 1
    assert e["state"] == "RESOLVED"  # remap_schema_field auto-remediated (Low tier)


def test_07_onboarding_wizard_end_to_end():
    src = str(config.HOLDBACK_DIR / "limits_covenants.csv")
    inferred = onboarding.infer_schema(src)
    assert inferred["row_count"] == 3000
    assert inferred["proposed_primary_key"] == ["covenant_id"]
    fks = [c["candidate_fk"] for c in inferred["columns"] if c["candidate_fk"]]
    assert "facilities.facility_id" in fks
    result = onboarding.provision_dataset("limits_covenants", "Limits & Covenants",
                                          src, inferred, db.state_get("sim_time"))
    assert set(result["checks"]) == {"completeness", "freshness", "uniqueness"}
    assert result["contract"]["version"] == 1
    assert db.scalar("SELECT COUNT(*) FROM limits_covenants") == 3000
    assert db.q1("SELECT * FROM connectors WHERE connector_id='conn-onboarded-limits_covenants'")


# --------------------------------------------------- AI observability

def test_08_all_agents_emit_telemetry_through_sdk():
    for agent_id in ("rwa-calc-agent", "gl-recon-agent", "report-narrative-agent",
                     "diagnosis-agent"):
        n = db.scalar("SELECT COUNT(*) FROM agent_telemetry WHERE agent_id=?", (agent_id,))
        assert n > 0, f"{agent_id} emitted no telemetry"


def test_09_drift_exception_with_lineage():
    e = db.q1("SELECT * FROM exceptions WHERE break_type='agent_output_drift'")
    assert e is not None
    detail = db.jload(e["detail_json"])
    assert "ratings_history" in detail["upstream_data_refs"]
    assert detail["upstream_exception_fingerprint"] == "rating_staleness|OBL-000042"
    assert detail["lineage"]


def test_10_calibration_and_evals():
    cal = metrics.calibration("gl-recon-agent")
    assert cal["bins"], "calibration plot has no data"
    for agent in ("rwa-calc-agent", "gl-recon-agent", "report-narrative-agent",
                  "diagnosis-agent"):
        r = evals.run_evals(agent, db.state_get("sim_time"))
        assert 0 <= r["pass_rate"] <= 1 and r["cases"] == 20
    # pre-fix, the stale Meridian rating fails the rwa-calc golden cases
    pre = db.q1("SELECT pass_rate FROM eval_results WHERE agent_id='rwa-calc-agent' "
                "ORDER BY id DESC LIMIT 1")
    assert pre["pass_rate"] < 1.0


# ------------------------------------------------------------ diagnosis

def _stale_exc():
    return db.q1("SELECT * FROM exceptions WHERE break_type='rating_staleness'")


def test_11_golden_path_cites_rb007():
    diag = db.jload(_stale_exc()["diagnosis_json"])
    assert diag["cited_runbook_id"] == "RB-007"
    assert diag["data_minimised"] is True


def test_12_masking_no_raw_obligor_names_in_outbound_payload():
    exc = _stale_exc()
    detail = db.jload(exc["detail_json"])
    masked, mask_log = masking.mask_exception(exc, detail)
    runbooks = retrieval.retrieve(exc, detail)
    evaluation = actions.evaluate(exc)
    payload = diagnose.build_llm_payload(
        exc, masked, runbooks,
        [e for e in evaluation["evaluations"] if e["permitted"]])
    outbound = json.dumps(payload)
    assert "Meridian Industrial Holdings" not in outbound
    assert "OBL-000042" not in outbound
    assert "Party-" in outbound                      # pseudonym present
    assert any(m["method"] == "amount_bucketed" for m in mask_log)
    for amount in ("4969871", str(int(abs(detail.get("rwa_impact", 0))))):
        assert amount not in outbound                # amounts bucketed, not raw


def test_13_cache_hit_with_api_disabled(monkeypatch):
    exc = _stale_exc()
    fake = {"root_cause": "cached diagnosis", "cited_runbook_id": "RB-007",
            "confidence": "high", "selected_action_id": "flag_rating_for_review",
            "rationale": "from cache", "source": "llm", "data_minimised": True}
    diagnose.cache_put(exc["fingerprint"], fake)
    monkeypatch.setattr(diagnose, "llm_responder", None)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = diagnose.diagnose(exc, actions.evaluate(exc))
    assert result["cache_hit"] is True
    assert result["root_cause"] == "cached diagnosis"
    # clean up so later tests see the live evaluation
    with diagnose._cache_lock:
        conn = diagnose._cache_conn()
        conn.execute("DELETE FROM diagnosis_cache WHERE fingerprint=?", (exc["fingerprint"],))
        conn.commit(); conn.close()


def test_14_blocked_llm_selection_rejected_and_falls_back(monkeypatch):
    exc = _stale_exc()
    evaluation = actions.evaluate(exc)
    calls = []

    def bad_responder(payload, **kw):
        calls.append(1)
        return {"root_cause": "x", "cited_runbook_id": "RB-007",
                "confidence": "high", "selected_action_id": "pause_agent",  # out of set
                "rationale": "invented"}

    monkeypatch.setattr(diagnose, "llm_responder", bad_responder)
    result = diagnose.diagnose(exc, evaluation)
    assert len(calls) == 2                                   # retried once
    assert result["selected_action_id"] == "none_recommend_manual"
    assert result["raw_rejected_suggestion"] == "pause_agent"  # raw suggestion logged


# --------------------------------------------------------------- gating

def _score_tier(break_type, action_id):
    exc = db.q1("SELECT * FROM exceptions WHERE break_type=?", (break_type,))
    return gating.score(exc, actions.action_by_id(action_id))["tier"]


def test_15_one_action_per_tier_including_agent_targeted():
    assert _score_tier("late_feed", "backfill_late_feed") == "Low"
    assert _score_tier("orphaned_exposure", "quarantine_record") == "Medium"
    assert _score_tier("rating_staleness", "apply_current_rating_rederive_rwa") == "High"
    assert _score_tier("agent_guardrail_cluster", "pause_agent") == "High"   # agent-targeted
    # GL break above materiality floors at Critical
    exc = db.q1("SELECT * FROM exceptions WHERE break_type='gl_recon_break' "
                "AND detail_json LIKE '%\"above_materiality\": true%'")
    tier = gating.score(exc, actions.action_by_id("suppress_downstream_publication"))["tier"]
    assert tier == "Critical"


def test_16_yaml_threshold_change_alters_tier_without_code_changes():
    path = config.CONFIG_DIR / "risk_gating.yaml"
    original = path.read_text(encoding="utf-8")
    try:
        cfg = yaml.safe_load(original)
        cfg["tiers"]["low_max"] = 0
        cfg["tiers"]["medium_max"] = 0    # everything scores above Medium now
        path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
        assert _score_tier("late_feed", "backfill_late_feed") != "Low"
    finally:
        path.write_text(original, encoding="utf-8")
    assert _score_tier("late_feed", "backfill_late_feed") == "Low"


# ------------------------------------------------------ workflow engine

def test_17_every_manifest_break_type_maps_to_catalogue_action():
    covered = set()
    for a in actions.catalogue():
        covered |= set(a["applicable_break_types"])
    assert MANIFEST_TYPES <= covered


def test_18_illegal_transitions_raise():
    resolved = db.q1("SELECT exception_id FROM exceptions WHERE state='RESOLVED'")
    with pytest.raises(sm.IllegalTransition):
        sm.transition(resolved["exception_id"], sm.EXECUTING)
    with pytest.raises(sm.IllegalTransition):
        sm.transition(resolved["exception_id"], sm.DETECTED)
    detected_like = db.q1("SELECT exception_id FROM exceptions WHERE state='AWAITING_APPROVAL'")
    with pytest.raises(sm.IllegalTransition):
        sm.transition(detected_like["exception_id"], sm.RESOLVED)  # must go via EXECUTING/VERIFYING


def test_19_failing_remediation_rolls_back_and_escalates(monkeypatch):
    exc = db.q1("SELECT * FROM exceptions WHERE break_type='gl_recon_break' "
                "AND state='AWAITING_APPROVAL' AND selected_action='propose_gl_adjustment'")
    assert exc, "expected the below-materiality GL break to be awaiting approval"

    def broken_executor(e, detail, sim_time):
        return {"before": "attempted", "after": "did nothing"}   # no task created

    monkeypatch.setitem(executors.EXECUTORS, "exec_propose_gl_adjustment", broken_executor)
    ok = wf.approve(exc["exception_id"], "test.approver", db.state_get("sim_time"))
    assert ok is False
    row = db.q1("SELECT state FROM exceptions WHERE exception_id=?", (exc["exception_id"],))
    assert row["state"] == "ESCALATED"
    events = [r["event_type"] for r in db.q(
        "SELECT event_type FROM remediation_log WHERE exception_id=? ORDER BY seq",
        (exc["exception_id"],))]
    assert "verification_failed" in events
    assert "rollback_executed" in events            # visible in the hash-chained log
    assert chain_log.verify()["valid"]


def test_20_same_break_type_different_permitted_sets():
    """rederive-RWA vs flag-for-review under different data states."""
    exc = _stale_exc()
    before = actions.evaluate(exc)
    assert "apply_current_rating_rederive_rwa" in before["permitted"]

    # approve the fix -> master rating updated -> newer_rating_exists now fails
    if exc["state"] == "AWAITING_APPROVAL":
        assert wf.approve(exc["exception_id"], "cro.test", db.state_get("sim_time"))
    after = actions.evaluate(db.q1(
        "SELECT * FROM exceptions WHERE exception_id=?", (exc["exception_id"],)))
    assert "apply_current_rating_rederive_rwa" not in after["permitted"]
    assert "flag_rating_for_review" in after["permitted"]     # fallback stays available


def test_21_golden_path_recovery_after_fix():
    # upstream RESOLVED -> the drift exception's blocked rerun becomes permitted
    wf.reevaluate_pending(db.state_get("sim_time"))
    drift = db.q1("SELECT * FROM exceptions WHERE break_type='agent_output_drift'")
    assert drift["state"] == "RESOLVED"
    assert drift["selected_action"] == "rerun_agent_corrected_input"
    assert metrics.drift_indicator("rwa-calc-agent")["mismatch_pct"] < 1.0
    post = evals.run_evals("rwa-calc-agent", db.state_get("sim_time"))
    assert post["pass_rate"] == 1.0                          # evals green post-fix


# ------------------------------------------- learned monitors & incidents

def test_21a_learned_anomaly_monitor_catches_unruled_break():
    """The duplicate-load volume spike is caught by the learned baseline
    monitor - no rule was written for it."""
    e = db.q1("SELECT * FROM exceptions WHERE break_type='anomaly' "
              "AND fingerprint LIKE 'anomaly|exposures_daily|row_count|%'")
    assert e is not None, "volume anomaly did not fire"
    detail = db.jload(e["detail_json"])
    assert detail["learned"] is True
    assert abs(detail["z_score"]) >= 3.0
    assert detail["business_date"] == "2026-06-07"      # the retry-duplicate day
    assert detail["metric"] == "completeness"            # scorecard mapping
    assert e["state"] == "RESOLVED"                      # Low-tier steward task
    assert e["selected_action"] == "raise_data_quality_task"
    # and the distribution monitors stayed quiet (no false positives)
    assert db.scalar("SELECT COUNT(*) FROM exceptions WHERE break_type='anomaly' "
                     "AND fingerprint LIKE '%avg:%'") == 0
    from backend.detection import anomaly
    status = anomaly.monitors_status()
    assert any(m["dataset"] == "exposures_daily" and m["metric"] == "row_count"
               and m["latest"] for m in status)


def test_21b_incident_correlation():
    from backend.workflow import incidents
    incs = incidents.build_incidents()
    assert incs, "no incidents built"
    # golden path: staleness + agent drift correlated via lineage
    golden = next((i for i in incs if any(m["break_type"] == "rating_staleness"
                                          for m in i["members"])), None)
    assert golden is not None
    types = {m["break_type"] for m in golden["members"]}
    assert "agent_output_drift" in types
    assert golden["spans_data_and_ai"] is True
    # duplicates + the learned volume anomaly correlated by table+date
    dupes = next((i for i in incs if any(m["break_type"] == "duplicate_exposures"
                                         for m in i["members"])), None)
    assert dupes is not None
    assert {m["break_type"] for m in dupes["members"]} >= {"duplicate_exposures", "anomaly"}


def test_21c_maker_checker_four_eyes_on_critical():
    exc = db.q1("SELECT * FROM exceptions WHERE risk_tier='Critical' "
                "AND state='AWAITING_APPROVAL'")
    assert exc, "expected the above-materiality GL break awaiting approval"
    sim = db.state_get("sim_time")
    # first approval records but does not execute
    r1 = wf.approve(exc["exception_id"], "approver.alpha", sim)
    assert r1 is None
    row = db.q1("SELECT state, approvals_json FROM exceptions WHERE exception_id=?",
                (exc["exception_id"],))
    assert row["state"] == "AWAITING_APPROVAL"
    assert len(db.jload(row["approvals_json"])) == 1
    # the same approver cannot provide the second approval
    with pytest.raises(sm.IllegalTransition):
        wf.approve(exc["exception_id"], "approver.alpha", sim)
    # a different approver completes four-eyes and execution proceeds
    r2 = wf.approve(exc["exception_id"], "approver.beta", sim)
    assert r2 is True
    row = db.q1("SELECT state, approver FROM exceptions WHERE exception_id=?",
                (exc["exception_id"],))
    assert row["state"] == "RESOLVED"
    assert "approver.alpha" in row["approver"] and "approver.beta" in row["approver"]
    assert chain_log.verify()["valid"]


def test_21d_lineage_graph_structure():
    from backend.app import lineage
    exc = db.q1("SELECT * FROM exceptions WHERE break_type='rating_staleness'")
    graph = lineage.build_graph(exc, db.jload(exc["detail_json"]))
    ids = {n["id"] for n in graph["nodes"]}
    assert {"obligors", "exposures_daily", "Credit Risk Daily Pack"} <= ids
    assert "rwa-calc-agent" in ids
    broken = [n for n in graph["nodes"] if n["status"] == "broken"]
    assert [n["id"] for n in broken] == ["obligors"]
    assert graph["blast_radius"]["agents"] >= 1
    assert graph["blast_radius"]["reports"] == 1
    assert all(any(n["id"] == e["from"] for n in graph["nodes"])
               and any(n["id"] == e["to"] for n in graph["nodes"])
               for e in graph["edges"])
    # agent exceptions get a graph too, with the agent as the broken node
    drift = db.q1("SELECT * FROM exceptions WHERE break_type='agent_output_drift'")
    agraph = lineage.build_graph(drift, db.jload(drift["detail_json"]))
    assert any(n["type"] == "agent" and n["status"] == "broken" for n in agraph["nodes"])


def test_21e_gating_whatif_simulation_is_readonly():
    original = (config.CONFIG_DIR / "risk_gating.yaml").read_text(encoding="utf-8")
    result = gating.simulate({"low_max": 0, "medium_max": 2})
    assert result["summary"]["evaluated"] > 0
    assert result["summary"]["changed"] >= 1
    assert result["summary"]["more_oversight"] >= 1
    # the Low-tier backfill would now gate above Low
    backfill = next((c for c in result["changes"]
                     if c["action"] == "backfill_late_feed"), None)
    assert backfill and backfill["tier_before"] == "Low" and backfill["escalated"]
    # read-only: config untouched, live scoring unchanged
    assert (config.CONFIG_DIR / "risk_gating.yaml").read_text(encoding="utf-8") == original
    assert _score_tier("late_feed", "backfill_late_feed") == "Low"


# -------------------------------------------------------------- chain log

def test_22_chain_verifies_and_tamper_breaks_it():
    assert chain_log.verify()["valid"]
    row = db.q1("SELECT seq, payload_json FROM remediation_log ORDER BY seq LIMIT 1 OFFSET 5")
    with db.tx() as conn:
        conn.execute("UPDATE remediation_log SET payload_json=? WHERE seq=?",
                     ('{"tampered": true}', row["seq"]))
    result = chain_log.verify()
    assert result["valid"] is False
    assert result["broken_at_seq"] == row["seq"]
    with db.tx() as conn:                                     # restore
        conn.execute("UPDATE remediation_log SET payload_json=? WHERE seq=?",
                     (row["payload_json"], row["seq"]))
    assert chain_log.verify()["valid"]


# -------------------------------------------------------------- reporting

def test_23_saved_views_persist_across_restart():
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO saved_views(user,view,name,config_json,created_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(user,view,name) DO UPDATE SET config_json=excluded.config_json",
            ("demo", "exceptions", "high-open", db.jdump({"severity": "high", "openOnly": True}), "now"))
    # simulate a restart: drop the connection, reopen the file
    with db._lock:
        db.get_conn().close()
        db._conn = None
    row = db.q1("SELECT config_json FROM saved_views WHERE user='demo' AND name='high-open'")
    assert db.jload(row["config_json"])["severity"] == "high"


def test_24_domain_drilldown_details():
    """Scorecard drilldown: datasets, rules run and exceptions per domain."""
    from backend.app import kpis
    sim = db.state_get("sim_time")

    d = kpis.domain_detail("Ratings", sim)
    assert {t["dataset"] for t in d["datasets"]} == {"obligors", "ratings_history"}
    ob = next(t for t in d["datasets"] if t["dataset"] == "obligors")
    assert ob["rows"] == 2000 and ob["connector"]["type"] == "rest_api"
    assert ob["contract_version"] == 1
    rule_ids = {r["rule_id"] for r in d["rules"]}
    assert {"rating_staleness", "timezone_inconsistency"} <= rule_ids
    stale_rule = next(r for r in d["rules"] if r["rule_id"] == "rating_staleness")
    assert stale_rule["total_exceptions"] >= 1
    assert {e["break_type"] for e in d["exceptions"]} >= {"rating_staleness"}

    agents = kpis.domain_detail("AI Agents", sim)
    assert {r["rule_id"] for r in agents["rules"]} == {
        "agent_output_drift", "agent_calibration_breach",
        "agent_override_spike", "agent_guardrail_cluster"}
    assert all(e["kind"] == "agent" for e in agents["exceptions"])

    # onboarded dataset (test_07) surfaces with its auto-provisioned checks
    lim = kpis.domain_detail("Limits & Covenants", sim)
    assert any(t["dataset"] == "limits_covenants" for t in lim["datasets"])
    assert {r["break_type"] for r in lim["rules"]
            if r["kind"] == "auto_provisioned"} == {"completeness", "freshness", "uniqueness"}


def test_25_user_defined_rules_end_to_end():
    """Human-authored rules (accuracy/completeness/timeliness templates) are
    validated against live schema, dry-runnable, and their breaches flow
    through the same exception -> diagnosis -> gated remediation loop."""
    from backend.detection import user_rules
    sim = db.state_get("sim_time")

    # validation rejects bad definitions (free-form input never reaches SQL)
    for bad, why in [
        ({"name": "x", "dataset": "nope", "category": "accuracy",
          "check_type": "range_check", "params": {"column": "lgd", "max": 1}}, "dataset"),
        ({"name": "x", "dataset": "exposures_daily", "category": "timeliness",
          "check_type": "range_check", "params": {}}, "category/template mismatch"),
        ({"name": "x", "dataset": "exposures_daily", "category": "accuracy",
          "check_type": "range_check", "params": {"column": "not_a_col", "max": 1}}, "column"),
    ]:
        clean, err = user_rules.validate(bad)
        assert err, f"expected rejection for {why}"

    # accuracy rule that breaches: LGD is generated in [0.25, 0.6]
    clean, err = user_rules.validate({
        "name": "LGD within policy range", "dataset": "exposures_daily",
        "category": "accuracy", "check_type": "range_check",
        "severity": "medium", "params": {"column": "lgd", "min": 0, "max": 0.5}})
    assert err is None
    dry = user_rules.evaluate(clean["dataset"], clean["check_type"], clean["params"], sim)
    assert dry["breached"] and dry["count"] > 0 and dry["sample"]

    rule = user_rules.create_rule(clean)

    # a rule that passes produces no candidate
    ok_clean, _ = user_rules.validate({
        "name": "LGD sane", "dataset": "exposures_daily", "category": "accuracy",
        "check_type": "range_check", "severity": "low",
        "params": {"column": "lgd", "min": 0, "max": 1}})
    ok_rule = user_rules.create_rule(ok_clean)
    fingerprints = {c["fingerprint"] for c in user_rules.check_user_rules(sim)}
    assert f"user_rule_breach|{rule['rule_id']}" in fingerprints
    assert f"user_rule_breach|{ok_rule['rule_id']}" not in fingerprints

    # breach -> exception -> diagnosis -> Low-tier task remediation -> RESOLVED
    new_ids = detection.raise_exceptions(sim)
    exc_id = next(i for i in new_ids
                  if db.q1("SELECT break_type FROM exceptions WHERE exception_id=?",
                           (i,))["break_type"] == "user_rule_breach")
    wf.process_exception(exc_id, sim)
    exc = db.q1("SELECT * FROM exceptions WHERE exception_id=?", (exc_id,))
    assert exc["state"] == "RESOLVED" and exc["auto"] == 1
    assert exc["selected_action"] == "raise_data_quality_task"
    detail = db.jload(exc["detail_json"])
    assert detail["metric"] == "accuracy"          # scorecard metric override
    assert db.q1("SELECT task_id FROM tasks WHERE exception_id=? AND task_type='data_quality'",
                 (exc_id,))
    diag = db.jload(exc["diagnosis_json"])
    assert diag["cited_runbook_id"] == "RB-019"

    # timeliness template validates too, and disabled rules stop evaluating
    t_clean, err = user_rules.validate({
        "name": "exposures fresh", "dataset": "exposures_daily",
        "category": "timeliness", "check_type": "freshness",
        "severity": "low", "params": {"max_age_hours": 48}})
    assert err is None
    user_rules.set_enabled(rule["rule_id"], False)
    assert f"user_rule_breach|{rule['rule_id']}" not in {
        c["fingerprint"] for c in user_rules.check_user_rules(sim)}

    # visible in the domain drilldown's rules list
    from backend.app import kpis
    dom = kpis.domain_detail("Credit Exposures", sim)
    assert any(r["kind"].startswith("user_defined") for r in dom["rules"])

    for rid in (rule["rule_id"], ok_rule["rule_id"]):
        user_rules.delete_rule(rid)


def test_26_board_pack_generates_with_live_data():
    from backend.reports import board_pack
    r = board_pack.generate(db.state_get("sim_time"))
    path = config.REPORTS_DIR / r["filename"]
    assert path.exists()
    html = path.read_text(encoding="utf-8")
    assert "RiskLens" in html and "AI Agent Fleet" in html
    assert "Meridian Industrial Holdings" in html or "exception" in html.lower()
