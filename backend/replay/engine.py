"""Scenario replay engine - the demo mechanism. Advances a simulated clock
(1 business day per N real seconds, adjustable), and at each tick: syncs all
connectors, runs detection, feeds new exceptions to the diagnosis worker,
re-evaluates blocked remediations, fires scheduled agent runs, and publishes
the daily report. Also supports jump-to-event and instant fast-forward."""
import threading
import time
from datetime import datetime, timedelta

from ..app import config, db
from ..connectors import registry
from ..detection import engine as detection
from ..diagnosis import worker
from ..workflow import engine as wf

_lock = threading.Lock()
_thread = None

# times of day at which something happens in the generated timeline
EVENT_HOURS = ["05:00:00", "06:30:00", "07:00:00", "08:00:00", "09:00:00",
               "09:30:00", "10:00:00", "17:00:00", "17:30:00"]


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def _parse(s: str) -> datetime:
    return datetime.fromisoformat(s)


def get_state() -> dict:
    return {
        "sim_time": db.state_get("sim_time", config.SIM_START),
        "playing": db.state_get("playing", "0") == "1",
        "seconds_per_day": float(db.state_get("seconds_per_day", "5")),
        "sim_start": config.SIM_START, "sim_end": config.SIM_END,
        "finished": db.state_get("sim_time", config.SIM_START) >= config.SIM_END,
    }


def process(sim_time: str):
    """One causal step at sim_time: ingest -> detect -> diagnose -> re-evaluate
    -> agent fleet -> publications."""
    registry.sync_all(sim_time)
    new_ids = detection.raise_exceptions(sim_time)
    for exc_id in new_ids:
        worker.enqueue(exc_id)
    wf.reevaluate_pending(sim_time)
    from ..agent_telemetry import fleet
    fleet.tick(sim_time)
    _publication_tick(sim_time)


def _publication_tick(sim_time: str):
    """Daily 17:00 publication of the Credit Risk Daily Pack (unless held) and
    the scheduled board-pack simulation."""
    sim_date = sim_time[:10]
    if sim_time < f"{sim_date}T17:00:00":
        return
    last_pub = db.state_get("last_publication_date", "")
    if last_pub >= sim_date:
        return
    db.state_set("last_publication_date", sim_date)
    bd = db.scalar("SELECT MAX(snapshot_date) FROM exposures_daily") or sim_date
    held = db.q1("SELECT id FROM publications WHERE business_date=? AND status='held'", (bd,))
    open_high = db.scalar(
        "SELECT COUNT(*) FROM exceptions WHERE severity IN ('high','critical') "
        "AND state NOT IN ('RESOLVED','REJECTED','SUPPRESSED')")
    if held:
        return  # suppressed publication stays held until the break resolves
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO publications(report_name,business_date,published_at,status,had_open_high_exceptions)"
            " VALUES(?,?,?,?,?)",
            ("Credit Risk Daily Pack", bd, sim_time, "published", open_high))
    # scheduled report simulation: stamp a board pack into the archive daily
    try:
        from ..reports import board_pack
        board_pack.generate(sim_time, scheduled=True)
    except Exception:
        pass


def _loop():
    last_real = time.monotonic()
    while True:
        time.sleep(0.25)
        with _lock:
            st = get_state()
            now = time.monotonic()
            elapsed, last_real = now - last_real, now
            if not st["playing"] or st["finished"]:
                continue
            advance = timedelta(seconds=elapsed * 86400.0 / st["seconds_per_day"])
            new_sim = min(_parse(st["sim_time"]) + advance, _parse(config.SIM_END))
            sim_iso = _iso(new_sim)
            db.state_set("sim_time", sim_iso)
            try:
                process(sim_iso)
            except Exception:
                import traceback
                traceback.print_exc()
            if sim_iso >= config.SIM_END:
                db.state_set("playing", "0")


def start_thread():
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True, name="replay-engine")
        _thread.start()


def play():
    db.state_set("playing", "1")


def pause():
    db.state_set("playing", "0")


def set_speed(seconds_per_day: float):
    db.state_set("seconds_per_day", max(0.5, min(seconds_per_day, 600)))


def _next_event_time(sim_time: str) -> str:
    d = _parse(sim_time)
    for day_offset in range(0, 15):
        day = (d + timedelta(days=day_offset)).strftime("%Y-%m-%d")
        for h in EVENT_HOURS:
            t = f"{day}T{h}"
            if t > sim_time:
                return min(t, config.SIM_END)
    return config.SIM_END


def jump_to_next_event() -> str:
    with _lock:
        sim = db.state_get("sim_time", config.SIM_START)
        target = _next_event_time(sim)
        db.state_set("sim_time", target)
        process(target)
        return target


def fast_forward(to_time: str | None = None):
    """Instant-load mode: step through every event time up to to_time so the
    full causal history (telemetry, exceptions, auto-remediations) is built."""
    to_time = to_time or config.SIM_END
    # never rewind: data is already ingested up to the current sim time
    to_time = max(to_time, db.state_get("sim_time", config.SIM_START))
    was_sync = worker.synchronous
    worker.synchronous = True
    try:
        with _lock:
            sim = db.state_get("sim_time", config.SIM_START)
            while sim < to_time:
                nxt = _next_event_time(sim)
                if nxt > to_time:
                    break
                sim = nxt
                db.state_set("sim_time", sim)
                process(sim)
            db.state_set("sim_time", min(to_time, config.SIM_END))
    finally:
        worker.synchronous = was_sync
    return db.state_get("sim_time")


def reset():
    """Wipe replay-produced state and start the timeline again (the
    diagnosis cache survives in its own DB file, so re-runs are instant)."""
    from ..app.db import tx
    pause()
    tables = ["obligors", "facilities", "exposures_daily", "collateral",
              "ratings_history", "gl_reconciliation", "limits_covenants",
              "exceptions", "remediation_log", "agent_telemetry", "quarantine",
              "tasks", "publications", "eval_results", "staged_batches",
              "undo_store", "reports_archive"]
    with tx() as conn:
        for t in tables:
            conn.execute(f"DELETE FROM {t}")
        conn.execute("DELETE FROM replay_state")
        conn.execute("UPDATE connectors SET last_sync=NULL, sync_health='pending'")
        conn.execute("DELETE FROM connectors WHERE connector_id LIKE 'conn-onboarded-%'")
        conn.execute("DELETE FROM provisioned_checks")
        conn.execute("DELETE FROM contracts_registry WHERE dataset='limits_covenants'")
    for p in config.CONTRACTS_DIR.glob("limits_covenants_v*.json"):
        p.unlink()
    db.state_set("sim_time", config.SIM_START)
    db.state_set("playing", "0")
    db.state_set("seconds_per_day", db.state_get("seconds_per_day", "5") or "5")
    from ..agent_telemetry.ingest import ensure_agents
    ensure_agents()
    process(config.SIM_START)
