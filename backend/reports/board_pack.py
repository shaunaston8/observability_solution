"""One-click board pack export: a dated, board-ready HTML snapshot of KPIs,
health scorecards, top open exceptions, agent fleet summary and remediation
activity. Also stamped into the reports archive daily by the scheduled-report
simulation during replay."""
import html

from ..app import config, db, kpis


def _esc(x) -> str:
    return html.escape(str(x if x is not None else "-"))


STYLE = """
body{font-family:Segoe UI,system-ui,sans-serif;background:#0b1220;color:#e2e8f0;margin:0;padding:40px}
h1{font-size:26px;margin:0 0 4px} h2{font-size:16px;color:#7dd3fc;margin:28px 0 10px;
text-transform:uppercase;letter-spacing:.12em} .sub{color:#94a3b8;font-size:13px}
table{border-collapse:collapse;width:100%;font-size:13px;margin-top:6px}
th{color:#94a3b8;text-align:left;font-weight:600;padding:6px 10px;border-bottom:1px solid #1e293b}
td{padding:6px 10px;border-bottom:1px solid #14203a}
.kpi{display:inline-block;background:#101a30;border:1px solid #1e293b;border-radius:10px;
padding:14px 22px;margin:6px 10px 6px 0;min-width:150px}
.kpi .v{font-size:24px;font-weight:700;color:#f8fafc}.kpi .l{font-size:11px;color:#94a3b8;
text-transform:uppercase;letter-spacing:.08em}
.green{color:#4ade80}.amber{color:#fbbf24}.red{color:#f87171}
.badge{padding:2px 8px;border-radius:99px;font-size:11px;font-weight:600}
.b-green{background:#052e16;color:#4ade80}.b-amber{background:#3b2404;color:#fbbf24}
.b-red{background:#3f0d0d;color:#f87171}
footer{margin-top:36px;color:#475569;font-size:11px}
"""


def generate(sim_time: str, scheduled: bool = False) -> dict:
    from ..agent_telemetry import metrics as agent_metrics
    from ..workflow import chain_log

    k = kpis.kpi_summary(sim_time)
    cards = kpis.scorecards(sim_time)
    fleet = agent_metrics.fleet_overview(sim_time)
    open_exc = db.q(
        "SELECT exception_id, kind, break_type, severity, title, state, risk_tier "
        "FROM exceptions WHERE state NOT IN ('RESOLVED','REJECTED','SUPPRESSED') "
        "ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
        "WHEN 'medium' THEN 2 ELSE 3 END LIMIT 12")
    activity = chain_log.entries(limit=15)
    chain = chain_log.verify()

    def badge(status):
        cls = {"green": "b-green", "amber": "b-amber", "red": "b-red"}.get(status, "b-amber")
        return f'<span class="badge {cls}">{_esc(status).upper()}</span>'

    rows_cards = "".join(
        f"<tr><td>{_esc(c['domain'])}</td>"
        + "".join(f"<td>{_esc(c['metrics'][m])}</td>" for m in kpis.METRICS)
        + f"<td>{_esc(c['overall'])}</td><td>{badge(c['status'])}</td></tr>"
        for c in cards)
    rows_exc = "".join(
        f"<tr><td>{_esc(e['exception_id'])}</td><td>{_esc(e['kind'])}</td>"
        f"<td>{_esc(e['break_type'])}</td><td class='{_esc(e['severity'])}'>{_esc(e['severity'])}</td>"
        f"<td>{_esc(e['title'])[:110]}</td><td>{_esc(e['state'])}</td></tr>"
        for e in open_exc) or "<tr><td colspan=6>No open exceptions.</td></tr>"
    def pct(v):
        return f"{v * 100:.0f}%" if v is not None else "-"

    rows_fleet = "".join(
        f"<tr><td>{_esc(a['agent_id'])}</td>"
        f"<td>{badge('green' if a['health'] == 'healthy' else ('red' if a['health'] == 'paused' else 'amber'))}</td>"
        f"<td>{_esc(a['runs'])}</td><td>{_esc(pct(a['success_rate']))}</td>"
        f"<td>{_esc(pct(a['override_rate']))}</td><td>{_esc(a['cost_today'])}</td>"
        f"<td>{_esc(pct(a['eval_pass_rate']))}</td></tr>"
        for a in fleet)
    rows_act = "".join(
        f"<tr><td>{_esc(a['ts'])[:16]}</td><td>{_esc(a['event_type'])}</td>"
        f"<td>{_esc(a['exception_id'])}</td><td>{_esc(a['actor'])}</td>"
        f"<td>{_esc(a['payload'].get('reason') or a['payload'].get('after') or a['payload'].get('to') or '')[:100]}</td></tr>"
        for a in activity)

    doc = f"""<!doctype html><html><head><meta charset="utf-8">
<title>RiskLens Board Pack - {sim_time[:10]}</title><style>{STYLE}</style></head><body>
<h1>RiskLens &mdash; Credit Risk Data &amp; AI Observability</h1>
<div class="sub">Board pack snapshot &middot; simulation time {_esc(sim_time)} &middot; one pane of glass across data and AI agents</div>
<h2>KPI Summary</h2>
<div class="kpi"><div class="v">{_esc(k['mttd_hours'])}h</div><div class="l">Mean time to detect</div></div>
<div class="kpi"><div class="v">{_esc(k['mttr_hours'])}h</div><div class="l">Mean time to resolve</div></div>
<div class="kpi"><div class="v">{_esc(k['auto_resolved'])}</div><div class="l">Auto-remediated</div></div>
<div class="kpi"><div class="v">{_esc(k['fte_hours_released'])}</div><div class="l">FTE hours released</div></div>
<div class="kpi"><div class="v">{_esc(k['incidents_reaching_reports'])}</div><div class="l">Incidents reaching reports</div></div>
<h2>Data &amp; AI Health Scorecards (RDARR)</h2>
<table><tr><th>Domain</th><th>Accuracy</th><th>Completeness</th><th>Timeliness</th><th>Adaptability</th><th>Overall</th><th>Status</th></tr>{rows_cards}</table>
<h2>Top Open Exceptions</h2>
<table><tr><th>ID</th><th>Kind</th><th>Break type</th><th>Severity</th><th>Title</th><th>State</th></tr>{rows_exc}</table>
<h2>AI Agent Fleet</h2>
<table><tr><th>Agent</th><th>Health</th><th>Runs</th><th>Success</th><th>Override</th><th>Cost today</th><th>Eval pass</th></tr>{rows_fleet}</table>
<h2>Remediation Activity (hash-chained)</h2>
<div class="sub">Chain integrity: <b class="{'green' if chain['valid'] else 'red'}">{'VERIFIED' if chain['valid'] else 'BROKEN'}</b> across {chain['entries']} entries</div>
<table><tr><th>Time</th><th>Event</th><th>Exception</th><th>Actor</th><th>Detail</th></tr>{rows_act}</table>
<footer>Generated by RiskLens. Synthetic data only (seed 42). Model risk controls per SR 11-7: challenge-and-approval applies to all High/Critical remediations.</footer>
</body></html>"""

    fname = f"board_pack_{sim_time.replace(':', '').replace('-', '')[:13]}{'_sched' if scheduled else ''}.html"
    path = config.REPORTS_DIR / fname
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)
    from datetime import datetime, timezone
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO reports_archive(kind,filename,created_at,sim_time,scheduled)"
            " VALUES(?,?,?,?,?)",
            ("board_pack", fname, datetime.now(timezone.utc).isoformat(),
             sim_time, 1 if scheduled else 0))
    return {"filename": fname, "sim_time": sim_time, "scheduled": scheduled}
