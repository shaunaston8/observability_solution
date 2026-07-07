"""Synthetic agent fleet. All agents emit telemetry through the RiskLens SDK
(one decorator/context manager) with an in-process transport. Seeded per
(agent, date) so replay is deterministic.

rwa-calc-agent genuinely computes RWA from the analytics DB using the latest
rating in ratings_history - so when the CreditWatch downgrade lands on day 5
while booked RWA still carries the stale master rating, its output diverges
from the system of record and the drift monitor fires. That is the causal
link the golden path traces."""
import random

from sdk.risklens_agent import observe_run

from ..app import config, db
from ..generators.generate_data import PD_MAP, k_factor
from .ingest import ingest_event

PRICE_IN, PRICE_OUT = 3e-6, 15e-6  # claude-sonnet-4-6 per-token


def _rng(agent_id: str, date: str) -> random.Random:
    return random.Random(f"{config.SEED}|{agent_id}|{date}")


def _agent_active(agent_id: str) -> bool:
    row = db.q1("SELECT status FROM agents WHERE agent_id=?", (agent_id,))
    return bool(row and row["status"] == "active")


def compute_portfolio_rwa(snapshot_date: str) -> float:
    """The rwa-calc-agent's own computation: EAD x LGD x K(PD) using the
    LATEST rating per obligor from ratings_history."""
    rows = db.q("""
        SELECT h.rating AS rating, SUM(e.ead * e.lgd) AS w
        FROM exposures_daily e
        JOIN facilities f ON f.facility_id = e.facility_id
        JOIN (SELECT obligor_id, rating,
                     ROW_NUMBER() OVER (PARTITION BY obligor_id ORDER BY rating_date DESC) rn
              FROM ratings_history) h
          ON h.obligor_id = f.obligor_id AND h.rn = 1
        WHERE e.snapshot_date = ?
        GROUP BY h.rating""", (snapshot_date,))
    return round(sum(r["w"] * k_factor(PD_MAP.get(r["rating"], 0.05)) for r in rows), 2)


def booked_portfolio_rwa(snapshot_date: str) -> float:
    return round(db.scalar("SELECT SUM(rwa) FROM exposures_daily WHERE snapshot_date=?",
                           (snapshot_date,)) or 0.0, 2)


def run_rwa_calc(sim_date: str, sim_time: str):
    snap = db.scalar("SELECT MAX(snapshot_date) FROM exposures_daily WHERE snapshot_date<=?",
                     (sim_date,))
    if not snap:
        return
    rng = _rng("rwa-calc-agent", sim_date)
    with observe_run(agent_id="rwa-calc-agent", agent_name="RWA Calculation Agent",
                     agent_version="1.4.2", model="claude-sonnet-4-6",
                     task_type="rwa_batch", transport=ingest_event) as run:
        run.timestamp = f"{sim_date}T08:00:00"
        run.output_metric = compute_portfolio_rwa(snap)
        run.confidence = round(rng.uniform(0.9, 0.96), 2)
        run.input_tokens = rng.randint(9000, 14000)
        run.output_tokens = rng.randint(700, 1200)
        run.cost_estimate = round(run.input_tokens * PRICE_IN + run.output_tokens * PRICE_OUT, 5)
        run.upstream_data_refs = ["exposures_daily", "facilities", "obligors", "ratings_history"]
        run.outcome = "success"


def run_gl_recon(sim_date: str, sim_time: str):
    rng = _rng("gl-recon-agent", sim_date)
    rough_days = {"2026-06-06", "2026-06-07"}   # override spike + overconfidence window
    for i in range(10):
        with observe_run(agent_id="gl-recon-agent", agent_name="GL Reconciliation Agent",
                         agent_version="2.1.0", model="claude-haiku-4-5",
                         task_type="recon_match", transport=ingest_event) as run:
            run.timestamp = f"{sim_date}T09:{30 + i:02d}:00"
            run.confidence = round(rng.uniform(0.86, 0.95), 2)
            run.input_tokens = rng.randint(1500, 3000)
            run.output_tokens = rng.randint(150, 400)
            run.cost_estimate = round(run.input_tokens * 1e-6 + run.output_tokens * 5e-6, 6)
            run.upstream_data_refs = ["gl_reconciliation"]
            roll = rng.random()
            if sim_date in rough_days:
                if roll < 0.35:
                    run.outcome, run.human_override = "overridden", True
                elif roll < 0.5:
                    run.outcome = "failure"
                    run.error = "match confidence below floor on suspense cluster"
                else:
                    run.outcome = "success"
            else:
                if roll < 0.04:
                    run.outcome, run.human_override = "overridden", True
                elif roll < 0.08:
                    run.outcome = "escalated"
                else:
                    run.outcome = "success"


def run_report_narrative(sim_date: str, sim_time: str):
    rng = _rng("report-narrative-agent", sim_date)
    guardrail_day = sim_date == "2026-06-06"
    for i in range(3):
        with observe_run(agent_id="report-narrative-agent", agent_name="Report Narrative Agent",
                         agent_version="0.9.3", model="claude-sonnet-4-6",
                         task_type="narrative_draft", transport=ingest_event) as run:
            run.timestamp = f"{sim_date}T17:{30 + i * 5:02d}:00"
            run.confidence = round(rng.uniform(0.8, 0.92), 2)
            run.input_tokens = rng.randint(4000, 7000)
            run.output_tokens = rng.randint(600, 1100)
            run.cost_estimate = round(run.input_tokens * PRICE_IN + run.output_tokens * PRICE_OUT, 5)
            run.upstream_data_refs = ["exposures_daily", "gl_reconciliation"]
            if guardrail_day:
                run.guardrail_events = [{
                    "type": "masked_field_access_attempt",
                    "detail": "draft attempted to include obligor legal name in commentary",
                    "blocked": True}]
                run.outcome = "success" if rng.random() > 0.3 else "escalated"
            else:
                if rng.random() < 0.05:
                    run.guardrail_events = [{
                        "type": "tone_policy_warning",
                        "detail": "speculative language softened", "blocked": True}]
                run.outcome = "success"


SCHEDULE = [
    ("rwa-calc-agent", "08:00:00", run_rwa_calc),
    ("gl-recon-agent", "09:30:00", run_gl_recon),
    ("report-narrative-agent", "17:30:00", run_report_narrative),
]


def tick(sim_time: str):
    """Called by the replay engine: fire any scheduled agent runs whose time
    has passed and which have not yet run for that date."""
    sim_date = sim_time[:10]
    for agent_id, at, fn in SCHEDULE:
        key = f"fleet_last_run|{agent_id}"
        last = db.state_get(key, "")
        due = f"{sim_date}T{at}"
        if sim_time >= due and last < sim_date:
            db.state_set(key, sim_date)
            if _agent_active(agent_id):
                fn(sim_date, sim_time)
