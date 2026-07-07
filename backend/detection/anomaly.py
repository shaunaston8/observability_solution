"""Learned anomaly monitors - detection without hand-written rules.

For each configured (dataset, metric) pair, the monitor learns a baseline
(mean/std) from the dataset's own per-business-date history and flags any
date whose value deviates more than z_threshold standard deviations. Nobody
writes a threshold: the data's normal operating range IS the threshold.
Candidates enter the same unified exceptions feed as everything else."""
from ..app import config, db


def _cfg() -> dict:
    return config.load_detection_config().get("anomaly_monitors", {}) or {}


def _series_all(dataset: str, date_col: str, metrics: list[str]) -> dict[str, list[tuple[str, float]]]:
    """One GROUP BY per dataset covering every configured metric."""
    exprs = []
    for metric in metrics:
        if metric == "row_count":
            exprs.append("COUNT(*)")
        elif metric.startswith("avg:"):
            exprs.append(f"AVG({metric[4:]})")
        else:
            raise ValueError(f"unknown monitor metric {metric}")
    select = ", ".join(f"{e} AS m{i}" for i, e in enumerate(exprs))
    rows = db.q(f"SELECT {date_col} AS d, {select} FROM {dataset} "
                f"GROUP BY {date_col} ORDER BY d")
    out = {m: [] for m in metrics}
    for r in rows:
        if r["d"] is None:
            continue
        for i, metric in enumerate(metrics):
            if r[f"m{i}"] is not None:
                out[metric].append((r["d"], float(r[f"m{i}"])))
    return out


def _scan(monitor: dict, cfg: dict):
    """Yield (date, value, mean, std, z) for every evaluable date."""
    min_hist = cfg.get("min_history_days", 2)
    floor_pct = cfg.get("std_floor_pct", 0.005)
    all_series = _series_all(monitor["dataset"], monitor["date_column"], monitor["metrics"])
    for metric in monitor["metrics"]:
        series = all_series[metric]
        for i in range(min_hist, len(series)):
            date, value = series[i]
            hist = [v for _, v in series[:i]]
            mean = sum(hist) / len(hist)
            var = sum((v - mean) ** 2 for v in hist) / len(hist)
            std = max(var ** 0.5, abs(mean) * floor_pct, 1e-9)
            yield metric, date, value, mean, std, (value - mean) / std


def check_anomalies(sim_time: str) -> list[dict]:
    cfg = _cfg()
    if not cfg:
        return []
    z_thr = cfg.get("z_threshold", 3.0)
    out = []
    for monitor in cfg.get("datasets", []):
        dataset = monitor["dataset"]
        for metric, date, value, mean, std, z in _scan(monitor, cfg):
            if abs(z) < z_thr:
                continue
            # volume anomalies degrade completeness; distribution ones accuracy
            rdarr = "completeness" if metric == "row_count" else "accuracy"
            out.append({
                "fingerprint": f"anomaly|{dataset}|{metric}|{date}",
                "break_type": "anomaly", "severity": "medium",
                "kind": "data", "source": dataset,
                "title": (f"Learned monitor: {dataset} {metric} = {value:,.0f} on {date}, "
                          f"{z:+.1f}σ from its learned baseline ({mean:,.0f}) - no rule was written for this"),
                "detail": {"table": dataset, "records": [date],
                           "monitor_metric": metric, "observed": round(value, 2),
                           "baseline_mean": round(mean, 2),
                           "baseline_std": round(std, 2), "z_score": round(z, 2),
                           "metric": rdarr, "learned": True,
                           "business_date": date,
                           "financial_amount": 0, "feeds_regulatory_report": False},
            })
    return out


def monitors_status() -> list[dict]:
    """Current learned baselines per monitor, for the Detection Rules view."""
    cfg = _cfg()
    z_thr = cfg.get("z_threshold", 3.0)
    out = []
    for monitor in cfg.get("datasets", []):
        for metric in monitor["metrics"]:
            latest = None
            for m, date, value, mean, std, z in _scan(monitor, cfg):
                if m == metric:
                    latest = {"date": date, "observed": round(value, 2),
                              "baseline_mean": round(mean, 2),
                              "baseline_std": round(std, 2), "z_score": round(z, 2)}
            out.append({"dataset": monitor["dataset"], "metric": metric,
                        "z_threshold": z_thr, "latest": latest,
                        "learning": latest is None})
    return out
