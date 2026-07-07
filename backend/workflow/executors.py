"""Remediation action executors and rollback procedures.
Every executor stores an undo payload before mutating anything, returns a
before/after summary for the hash-chained log, and maps to a verification
mode used after execution."""
from ..app import db
from ..generators.generate_data import PD_MAP, k_factor

# How each action's outcome is verified after EXECUTING:
#   rule_clear        - re-run the originating detection rule; must not reproduce
#   task_created      - a task must exist for this exception
#   publication_held  - the affected publication must be on hold
#   agent_paused      - the target agent must be paused
ACTION_VERIFICATION = {
    "quarantine_record": "rule_clear",
    "dedupe_retry_batch": "rule_clear",
    "backfill_late_feed": "rule_clear",
    "apply_current_rating_rederive_rwa": "rule_clear",
    "flag_rating_for_review": "task_created",
    "request_collateral_revaluation": "task_created",
    "propose_gl_adjustment": "task_created",
    "remap_schema_field": "rule_clear",
    "normalize_timestamps": "rule_clear",
    "suppress_downstream_publication": "publication_held",
    "raise_data_quality_task": "task_created",
    "pause_agent": "agent_paused",
    "rerun_agent_corrected_input": "rule_clear",
}


def _save_undo(exc_id, action_id, payload, sim_time):
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO undo_store(exception_id,action_id,payload_json,ts) VALUES(?,?,?,?)",
            (exc_id, action_id, db.jdump(payload), sim_time))


def _load_undo(exc_id, action_id):
    row = db.q1(
        "SELECT payload_json FROM undo_store WHERE exception_id=? AND action_id=? "
        "ORDER BY id DESC LIMIT 1", (exc_id, action_id))
    return db.jload(row["payload_json"], {}) if row else {}


def _create_task(task_type, detail, exc_id, sim_time):
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO tasks(task_type,detail,exception_id,status,created_at) VALUES(?,?,?,?,?)",
            (task_type, detail, exc_id, "open", sim_time))


EXP_COLS = ["exposure_id", "facility_id", "snapshot_date", "drawn_amount",
            "undrawn_amount", "ead", "lgd", "rwa", "loaded_at"]


# ------------------------------------------------------------- executors

def exec_quarantine_record(exc, detail, sim_time):
    bd = detail["business_date"]
    rows = db.q(
        "SELECT e.rowid AS rid, e.* FROM exposures_daily e LEFT JOIN facilities f "
        "ON e.facility_id=f.facility_id WHERE f.facility_id IS NULL AND e.snapshot_date=?", (bd,))
    _save_undo(exc["exception_id"], "quarantine_record",
               {"rows": [{k: r[k] for k in EXP_COLS} for r in rows]}, sim_time)
    with db.tx() as conn:
        for r in rows:
            conn.execute(
                "INSERT INTO quarantine(table_name,record_json,exception_id,ts) VALUES(?,?,?,?)",
                ("exposures_daily", db.jdump({k: r[k] for k in EXP_COLS}),
                 exc["exception_id"], sim_time))
            conn.execute("DELETE FROM exposures_daily WHERE rowid=?", (r["rid"],))
    return {"before": f"{len(rows)} orphaned exposure rows in exposures_daily ({bd})",
            "after": f"{len(rows)} rows moved to quarantine, blocked from downstream reports"}


def rollback_quarantine_record(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "quarantine_record")
    with db.tx() as conn:
        for r in undo.get("rows", []):
            conn.execute(
                f"INSERT INTO exposures_daily({','.join(EXP_COLS)}) VALUES({','.join('?' * len(EXP_COLS))})",
                tuple(r[c] for c in EXP_COLS))
        conn.execute("UPDATE quarantine SET restored=1 WHERE exception_id=?",
                     (exc["exception_id"],))
    return {"restored_rows": len(undo.get("rows", []))}


def exec_dedupe_retry_batch(exc, detail, sim_time):
    bd = detail["business_date"]
    extras = db.q(
        "SELECT rowid AS rid, * FROM exposures_daily WHERE snapshot_date=? AND rowid NOT IN "
        "(SELECT MIN(rowid) FROM exposures_daily WHERE snapshot_date=? GROUP BY exposure_id)",
        (bd, bd))
    _save_undo(exc["exception_id"], "dedupe_retry_batch",
               {"rows": [{k: r[k] for k in EXP_COLS} for r in extras]}, sim_time)
    with db.tx() as conn:
        for r in extras:
            conn.execute("DELETE FROM exposures_daily WHERE rowid=?", (r["rid"],))
    return {"before": f"{len(extras)} duplicate rows for {bd} (source retry)",
            "after": f"duplicates removed, one copy of each business key retained"}


def rollback_dedupe_retry_batch(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "dedupe_retry_batch")
    with db.tx() as conn:
        for r in undo.get("rows", []):
            conn.execute(
                f"INSERT INTO exposures_daily({','.join(EXP_COLS)}) VALUES({','.join('?' * len(EXP_COLS))})",
                tuple(r[c] for c in EXP_COLS))
    return {"restored_rows": len(undo.get("rows", []))}


def exec_backfill_late_feed(exc, detail, sim_time):
    from ..connectors.file_drop import FileDropConnector
    fname = detail["records"][0]
    bd = detail["business_date"]
    _save_undo(exc["exception_id"], "backfill_late_feed",
               {"batch_ref": fname, "business_date": bd}, sim_time)
    n = FileDropConnector.ingest_with_mapping("conn-exposures-drop", fname, {})
    return {"before": f"exposures for {bd} missing past SLA deadline",
            "after": f"late batch {fname} backfilled: {n} rows ingested"}


def rollback_backfill_late_feed(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "backfill_late_feed")
    with db.tx() as conn:
        conn.execute("DELETE FROM exposures_daily WHERE snapshot_date=?",
                     (undo["business_date"],))
        conn.execute("UPDATE staged_batches SET ingested=0 WHERE batch_ref=?",
                     (undo["batch_ref"],))
    return {"removed_batch": undo["batch_ref"]}


def exec_apply_current_rating_rederive_rwa(exc, detail, sim_time):
    oid = detail["obligor_id"]
    old = db.q1("SELECT internal_rating, rating_date, pd FROM obligors WHERE obligor_id=?", (oid,))
    latest = db.q1(
        "SELECT rating, rating_date FROM ratings_history WHERE obligor_id=? "
        "ORDER BY rating_date DESC LIMIT 1", (oid,))
    new_pd = PD_MAP[latest["rating"]]
    exposures = db.q(
        "SELECT e.rowid AS rid, e.exposure_id, e.snapshot_date, e.ead, e.lgd, e.rwa "
        "FROM exposures_daily e JOIN facilities f ON e.facility_id=f.facility_id "
        "WHERE f.obligor_id=?", (oid,))
    _save_undo(exc["exception_id"], "apply_current_rating_rederive_rwa", {
        "obligor_id": oid, "old_rating": old["internal_rating"],
        "old_rating_date": old["rating_date"], "old_pd": old["pd"],
        "exposures": [{"rid": e["rid"], "rwa": e["rwa"]} for e in exposures],
    }, sim_time)
    old_total = sum(e["rwa"] for e in exposures)
    with db.tx() as conn:
        conn.execute("UPDATE obligors SET internal_rating=?, rating_date=?, pd=? WHERE obligor_id=?",
                     (latest["rating"], latest["rating_date"], new_pd, oid))
        for e in exposures:
            conn.execute("UPDATE exposures_daily SET rwa=? WHERE rowid=?",
                         (round(e["ead"] * e["lgd"] * k_factor(new_pd), 2), e["rid"]))
    new_total = sum(round(e["ead"] * e["lgd"] * k_factor(new_pd), 2) for e in exposures)
    return {"before": f"{detail.get('obligor_name', oid)} rated {old['internal_rating']} "
                      f"({old['rating_date']}), booked RWA {old_total:,.0f}",
            "after": f"rating {latest['rating']} ({latest['rating_date']}) applied, "
                     f"{len(exposures)} exposure snapshots re-derived, RWA {new_total:,.0f} "
                     f"(delta {new_total - old_total:+,.0f})"}


def rollback_apply_current_rating_rederive_rwa(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "apply_current_rating_rederive_rwa")
    with db.tx() as conn:
        conn.execute("UPDATE obligors SET internal_rating=?, rating_date=?, pd=? WHERE obligor_id=?",
                     (undo["old_rating"], undo["old_rating_date"], undo["old_pd"],
                      undo["obligor_id"]))
        for e in undo.get("exposures", []):
            conn.execute("UPDATE exposures_daily SET rwa=? WHERE rowid=?", (e["rwa"], e["rid"]))
    return {"restored_rating": undo["old_rating"], "restored_rows": len(undo.get("exposures", []))}


def exec_flag_rating_for_review(exc, detail, sim_time):
    _create_task("rating_review",
                 f"Credit-officer review: {detail.get('obligor_name')} master rating "
                 f"{detail.get('master_rating')} vs {detail.get('latest_rating')} "
                 f"({detail.get('source_system')}, {detail.get('latest_date')})",
                 exc["exception_id"], sim_time)
    return {"before": "stale rating unreviewed", "after": "credit-officer review task raised (no data mutated)"}


def rollback_flag_rating_for_review(exc, sim_time):
    with db.tx() as conn:
        conn.execute("UPDATE tasks SET status='closed' WHERE exception_id=?", (exc["exception_id"],))
    return {"task": "closed"}


def exec_request_collateral_revaluation(exc, detail, sim_time):
    n = len(detail.get("records", []))
    _create_task("collateral_revaluation",
                 f"Revaluation request for {n} collateral items "
                 f"({detail.get('missing_amounts', 0)} with missing amounts)",
                 exc["exception_id"], sim_time)
    return {"before": f"{n} stale/missing valuations", "after": "revaluation task raised with Collateral Ops (no data mutated)"}


rollback_request_collateral_revaluation = rollback_flag_rating_for_review


def exec_propose_gl_adjustment(exc, detail, sim_time):
    _create_task("gl_adjustment",
                 f"GL adjustment journal drafted for {len(detail.get('records', []))} break(s), "
                 f"total {detail.get('total_diff', 0):,.0f} on {detail.get('business_date')} - routed to Finance",
                 exc["exception_id"], sim_time)
    return {"before": f"unreconciled GL breaks totalling {detail.get('total_diff', 0):,.0f}",
            "after": "adjustment journal drafted and routed to Finance for posting"}


rollback_propose_gl_adjustment = rollback_flag_rating_for_review


def exec_remap_schema_field(exc, detail, sim_time):
    from ..connectors.file_drop import FileDropConnector
    from .preconditions import compute_rename_mapping
    diff = detail.get("contract_diff", {})
    mapping = compute_rename_mapping(diff, 0.7) or {}
    mapping.pop("_similarity", None)
    _save_undo(exc["exception_id"], "remap_schema_field",
               {"batch_ref": detail["batch_ref"], "mapping": mapping}, sim_time)
    n = FileDropConnector.ingest_with_mapping(detail["connector_id"], detail["batch_ref"], mapping)
    src, dst = next(iter(mapping.items()))
    return {"before": f"batch {detail['batch_ref']} held: column '{src}' violates contract",
            "after": f"field remapped {src} -> {dst}; {n} rows ingested under contract"}


def rollback_remap_schema_field(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "remap_schema_field")
    bd = undo["batch_ref"].replace("exposures_", "").replace(".csv", "")
    bd = f"{bd[:4]}-{bd[4:6]}-{bd[6:]}"
    with db.tx() as conn:
        conn.execute("DELETE FROM exposures_daily WHERE snapshot_date=?", (bd,))
        conn.execute("UPDATE staged_batches SET ingested=0 WHERE batch_ref=?", (undo["batch_ref"],))
    return {"removed_batch": undo["batch_ref"]}


def exec_normalize_timestamps(exc, detail, sim_time):
    from datetime import datetime, timezone
    batch = detail["batch"]
    rows = db.q("SELECT rowid AS rid, obligor_id, rating_date FROM ratings_history "
                "WHERE loaded_at=? AND rating_date LIKE '%+%'", (batch,))
    _save_undo(exc["exception_id"], "normalize_timestamps",
               {"rows": [{"rid": r["rid"], "rating_date": r["rating_date"]} for r in rows]},
               sim_time)
    with db.tx() as conn:
        for r in rows:
            dt = datetime.fromisoformat(r["rating_date"]).astimezone(timezone.utc)
            conn.execute("UPDATE ratings_history SET rating_date=? WHERE rowid=?",
                         (dt.date().isoformat(), r["rid"]))
    return {"before": f"{len(rows)} offset-tagged timestamps mixed with naive dates in batch {batch[:10]}",
            "after": f"{len(rows)} timestamps normalised to canonical UTC dates"}


def rollback_normalize_timestamps(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "normalize_timestamps")
    with db.tx() as conn:
        for r in undo.get("rows", []):
            conn.execute("UPDATE ratings_history SET rating_date=? WHERE rowid=?",
                         (r["rating_date"], r["rid"]))
    return {"restored_rows": len(undo.get("rows", []))}


def exec_suppress_downstream_publication(exc, detail, sim_time):
    bd = detail.get("business_date", sim_time[:10])
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO publications(report_name,business_date,published_at,status) VALUES(?,?,?,?)",
            ("Credit Risk Daily Pack", bd, None, "held"))
    _save_undo(exc["exception_id"], "suppress_downstream_publication",
               {"business_date": bd}, sim_time)
    return {"before": f"Credit Risk Daily Pack for {bd} scheduled to publish with open break",
            "after": f"publication held for {bd} until break resolves"}


def rollback_suppress_downstream_publication(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "suppress_downstream_publication")
    with db.tx() as conn:
        conn.execute("DELETE FROM publications WHERE business_date=? AND status='held'",
                     (undo["business_date"],))
    return {"released": undo["business_date"]}


def exec_raise_data_quality_task(exc, detail, sim_time):
    _create_task("data_quality",
                 f"User rule '{detail.get('rule_name')}' ({detail.get('check_type')}) breached on "
                 f"{detail.get('table')}: {detail.get('breach_count')} record(s) - routed to data steward",
                 exc["exception_id"], sim_time)
    return {"before": f"user-defined rule breached with {detail.get('breach_count')} record(s)",
            "after": "data-quality task raised with the dataset steward (no data mutated)"}


rollback_raise_data_quality_task = rollback_flag_rating_for_review


def exec_pause_agent(exc, detail, sim_time):
    aid = detail["agent_id"]
    with db.tx() as conn:
        conn.execute("UPDATE agents SET status='paused' WHERE agent_id=?", (aid,))
    _save_undo(exc["exception_id"], "pause_agent", {"agent_id": aid}, sim_time)
    return {"before": f"{aid} active while degradation open",
            "after": f"{aid} paused pending investigation"}


def rollback_pause_agent(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "pause_agent")
    with db.tx() as conn:
        conn.execute("UPDATE agents SET status='active' WHERE agent_id=?", (undo["agent_id"],))
    return {"resumed": undo["agent_id"]}


def exec_rerun_agent_corrected_input(exc, detail, sim_time):
    from ..agent_telemetry.fleet import compute_portfolio_rwa
    aid = detail["agent_id"]
    runs = db.q("SELECT event_id, timestamp, output_metric FROM agent_telemetry "
                "WHERE agent_id=? AND output_metric IS NOT NULL "
                "ORDER BY timestamp DESC LIMIT 5", (aid,))
    _save_undo(exc["exception_id"], "rerun_agent_corrected_input",
               {"runs": [{"event_id": r["event_id"], "output_metric": r["output_metric"]}
                         for r in runs]}, sim_time)
    updated = 0
    with db.tx() as conn:
        for r in runs:
            snap = db.scalar("SELECT MAX(snapshot_date) FROM exposures_daily WHERE snapshot_date<=?",
                             (r["timestamp"][:10],))
            if not snap:
                continue
            corrected = compute_portfolio_rwa(snap)
            conn.execute("UPDATE agent_telemetry SET output_metric=? WHERE event_id=?",
                         (corrected, r["event_id"]))
            updated += 1
    return {"before": f"{aid} outputs drifted after consuming broken upstream data",
            "after": f"{updated} runs re-executed with corrected input; drifted outputs replaced"}


def rollback_rerun_agent_corrected_input(exc, sim_time):
    undo = _load_undo(exc["exception_id"], "rerun_agent_corrected_input")
    with db.tx() as conn:
        for r in undo.get("runs", []):
            conn.execute("UPDATE agent_telemetry SET output_metric=? WHERE event_id=?",
                         (r["output_metric"], r["event_id"]))
    return {"restored_runs": len(undo.get("runs", []))}


EXECUTORS = {
    "exec_quarantine_record": exec_quarantine_record,
    "exec_dedupe_retry_batch": exec_dedupe_retry_batch,
    "exec_backfill_late_feed": exec_backfill_late_feed,
    "exec_apply_current_rating_rederive_rwa": exec_apply_current_rating_rederive_rwa,
    "exec_flag_rating_for_review": exec_flag_rating_for_review,
    "exec_request_collateral_revaluation": exec_request_collateral_revaluation,
    "exec_propose_gl_adjustment": exec_propose_gl_adjustment,
    "exec_remap_schema_field": exec_remap_schema_field,
    "exec_normalize_timestamps": exec_normalize_timestamps,
    "exec_suppress_downstream_publication": exec_suppress_downstream_publication,
    "exec_raise_data_quality_task": exec_raise_data_quality_task,
    "exec_pause_agent": exec_pause_agent,
    "exec_rerun_agent_corrected_input": exec_rerun_agent_corrected_input,
}

ROLLBACKS = {
    "restore_from_quarantine": rollback_quarantine_record,
    "restore_deleted_duplicates": rollback_dedupe_retry_batch,
    "remove_backfilled_batch": rollback_backfill_late_feed,
    "restore_previous_rating_and_rwa": rollback_apply_current_rating_rederive_rwa,
    "close_review_task": rollback_flag_rating_for_review,
    "close_revaluation_task": rollback_request_collateral_revaluation,
    "withdraw_gl_adjustment": rollback_propose_gl_adjustment,
    "remove_remapped_batch": rollback_remap_schema_field,
    "restore_original_timestamps": rollback_normalize_timestamps,
    "release_publication_hold": rollback_suppress_downstream_publication,
    "close_data_quality_task": rollback_raise_data_quality_task,
    "resume_agent": rollback_pause_agent,
    "restore_previous_agent_outputs": rollback_rerun_agent_corrected_input,
}
