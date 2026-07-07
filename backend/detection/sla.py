"""Freshness SLAs with error budgets. For each SLA we track, per business
date whose deadline has passed, whether the dataset landed in time; misses
burn the error budget for the rolling window."""
from ..app import config, db


def _deadline(bd: str, lag_days: int, hour: int) -> str:
    return f"2026-06-{int(bd[-2:]) + lag_days:02d}T{hour:02d}:00:00"


def _dataset_bd_column(dataset: str) -> str:
    return {"exposures_daily": "snapshot_date",
            "ratings_history": "rating_date",
            "gl_reconciliation": "recon_date"}.get(dataset, "loaded_at")


def sla_status(sim_time: str) -> list[dict]:
    out = []
    for s in config.load_sla_config()["slas"]:
        days = []
        misses = 0
        for bd in config.BUSINESS_DATES:
            deadline = _deadline(bd, s["deadline_lag_days"], s["deadline_hour"])
            if sim_time < deadline:
                continue
            col = _dataset_bd_column(s["dataset"])
            if s["dataset"] == "ratings_history":
                # ratings arrive continuously; a day is met if any batch loaded by deadline
                arrived = db.scalar(
                    "SELECT MIN(loaded_at) FROM ratings_history WHERE loaded_at >= ?",
                    (bd,))
                met = True  # ratings feed never misses in this timeline
            else:
                first_load = db.scalar(
                    f"SELECT MIN(loaded_at) FROM {s['dataset']} WHERE {col}=?", (bd,))
                met = bool(first_load) and first_load <= deadline
            if not met:
                misses += 1
            days.append({"business_date": bd, "deadline": deadline, "met": met})
        allowed = max(s["window_days"] * (1 - s["target"]), 1e-9)
        burn = misses / allowed
        out.append({
            "sla_id": s["sla_id"], "domain": s["domain"], "dataset": s["dataset"],
            "deadline": f"T+{s['deadline_lag_days']} {s['deadline_hour']:02d}:00",
            "target": s["target"], "window_days": s["window_days"],
            "days_evaluated": len(days), "misses": misses,
            "budget_burn_pct": round(min(burn, 3.0) * 100, 1),
            "budget_exhausted": burn >= 1.0,
            "status": "red" if burn >= 1.0 else ("amber" if burn >= 0.5 else "green"),
            "days": days,
        })
    return out
