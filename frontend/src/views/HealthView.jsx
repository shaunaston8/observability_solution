import { useEffect, useState } from 'react'
import { ArrowLeft, Settings2 } from 'lucide-react'
import { api, fmtNum, put, SEV_COLOR, STATE_COLOR, TIER_COLOR, usePoll } from '../api'
import { Badge, Btn, Card, Empty, Stat, StatusDot, Tip } from '../components/ui'
import { navigate, openException } from '../router'
import { METRIC_TIPS, TIPS } from '../tooltips'

const METRICS = ['accuracy', 'completeness', 'timeliness', 'adaptability']

function DomainDetail({ domain, onBack }) {
  const [d] = usePoll(`/api/domains/${encodeURIComponent(domain)}`, 2500)
  if (!d) return null
  const openCount = d.exceptions.filter((e) => !['RESOLVED', 'REJECTED', 'SUPPRESSED'].includes(e.state)).length
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <Btn kind="ghost" onClick={onBack}><ArrowLeft size={13} className="inline -mt-0.5" /> Health</Btn>
        <h2 className="text-base font-bold text-slate-100">{domain}</h2>
        <Badge className={openCount ? 'text-orange-300 border-orange-900 bg-orange-950/50'
          : 'text-emerald-300 border-emerald-900 bg-emerald-950/50'}>
          {openCount ? `${openCount} OPEN EXCEPTION${openCount > 1 ? 'S' : ''}` : 'ALL CLEAR'}
        </Badge>
      </div>

      <Card title={`Datasets (${d.datasets.length}) — loaded through the connector framework`} help={TIPS.domainDatasets}>
        <table className="w-full text-xs">
          <thead><tr className="text-slate-500 text-left">
            {['dataset', 'rows', 'last loaded', 'connector', 'type', 'sync health', 'contract', 'freshness'].map((h) => (
              <th key={h} className="py-1 pr-3 font-medium">{h}</th>))}
          </tr></thead>
          <tbody>
            {d.datasets.map((t) => (
              <tr key={t.dataset} className="border-t border-slate-800/60">
                <td className="py-1.5 pr-3 mono text-slate-200">{t.dataset}</td>
                <td className="py-1.5 pr-3 mono">{t.rows.toLocaleString()}</td>
                <td className="py-1.5 pr-3 mono text-slate-500">{t.latest_loaded_at?.slice(0, 16) || '—'}</td>
                <td className="py-1.5 pr-3 text-slate-400">{t.connector?.name || '—'}</td>
                <td className="py-1.5 pr-3 mono text-slate-500">{t.connector?.type || ''}</td>
                <td className="py-1.5 pr-3">
                  {t.connector && (
                    <Badge className={t.connector.sync_health === 'healthy'
                      ? 'text-emerald-300 border-emerald-900 bg-emerald-950/50'
                      : 'text-orange-300 border-orange-900 bg-orange-950/50'}>
                      {t.connector.sync_health}
                    </Badge>)}
                </td>
                <td className="py-1.5 pr-3 mono text-sky-300">{t.contract_version ? `v${t.contract_version}` : '—'}</td>
                <td className="py-1.5 pr-3 mono text-slate-500">{t.freshness_expectation || '—'}</td>
              </tr>
            ))}
            {d.datasets.length === 0 && <tr><td colSpan={8}><Empty>No datasets in this domain yet.</Empty></td></tr>}
          </tbody>
        </table>
      </Card>

      <Card title={`Rules run (${d.rules.length}) — evaluated continuously against live state`} help={TIPS.domainRules}>
        <table className="w-full text-xs">
          <thead><tr className="text-slate-500 text-left">
            {['rule', 'dataset', 'metric', 'severity', 'schedule', 'raised', 'open', 'description'].map((h) => (
              <th key={h} className="py-1 pr-3 font-medium">{h}</th>))}
          </tr></thead>
          <tbody>
            {d.rules.map((r) => (
              <tr key={r.rule_id} className="border-t border-slate-800/60">
                <td className="py-1.5 pr-3">
                  <span className="mono text-slate-200">{r.rule_id}</span>
                  {r.kind === 'auto_provisioned' && (
                    <Badge className="ml-1.5 text-sky-300 border-sky-900 bg-sky-950/40">auto-provisioned</Badge>)}
                </td>
                <td className="py-1.5 pr-3 mono text-slate-500">{r.dataset}</td>
                <td className="py-1.5 pr-3 capitalize text-slate-400">{r.metric}</td>
                <td className="py-1.5 pr-3"><Badge className={SEV_COLOR[r.severity]}>{r.severity}</Badge></td>
                <td className="py-1.5 pr-3 text-slate-500">{r.schedule}</td>
                <td className="py-1.5 pr-3 mono">{r.total_exceptions}</td>
                <td className={`py-1.5 pr-3 mono font-bold ${r.open_exceptions ? 'text-orange-300' : 'text-slate-500'}`}>
                  {r.open_exceptions}
                </td>
                <td className="py-1.5 pr-3 text-slate-500 max-w-md truncate" title={r.description}>{r.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card title={`Exceptions in this domain (${d.exceptions.length}) — click through for diagnosis & lineage`} help={TIPS.domainExceptions}>
        {d.exceptions.length === 0 && <Empty>No exceptions raised in this domain.</Empty>}
        <div className="space-y-1">
          {d.exceptions.map((e) => (
            <button key={e.exception_id} onClick={() => openException(e.exception_id)}
              className="w-full flex items-center gap-2 text-left text-xs py-1.5 px-2 rounded-lg
                hover:bg-slate-800/50 border border-transparent hover:border-slate-800">
              <Badge className={SEV_COLOR[e.severity]}>{e.severity}</Badge>
              <span className="mono text-slate-500">{e.break_type}</span>
              <span className={`font-bold ${STATE_COLOR[e.state]}`}>{e.state}</span>
              {e.risk_tier && <Badge className={TIER_COLOR[e.risk_tier]}>{e.risk_tier}</Badge>}
              <span className="text-slate-300 truncate flex-1">{e.title}</span>
              <span className="mono text-slate-600 shrink-0">{e.detected_at?.slice(5, 16)}</span>
            </button>
          ))}
        </div>
      </Card>
    </div>
  )
}

function MetricBar({ label, value }) {
  const color = value >= 85 ? 'bg-emerald-500' : value >= 60 ? 'bg-amber-500' : 'bg-red-500'
  return (
    <div>
      <div className="flex justify-between text-[11px] mb-0.5">
        <Tip text={METRIC_TIPS[label]}>
          <span className="text-slate-400 capitalize border-b border-dotted border-slate-700">{label}</span>
        </Tip>
        <span className="mono text-slate-300">{value}</span>
      </div>
      <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
        <div className={`h-full ${color} transition-all duration-700`} style={{ width: `${value}%` }} />
      </div>
    </div>
  )
}

export default function HealthView({ params = [] }) {
  const [data] = usePoll('/api/scorecards', 2000)
  const [cfg, setCfg] = useState(null)
  const [showCfg, setShowCfg] = useState(false)

  useEffect(() => { api('/api/scorecard-config').then((c) => setCfg(c || {})) }, [])

  if (params[0] === 'domain' && params[1]) {
    return <DomainDetail domain={params[1]} onBack={() => navigate('health')} />
  }
  if (!data) return null
  const { kpis, scorecards, slas } = data
  const hidden = new Set(cfg?.hidden_domains || [])
  const shownMetrics = cfg?.metrics?.length ? cfg.metrics : METRICS
  const cards = scorecards.filter((c) => !hidden.has(c.domain))

  const toggleDomain = (d) => {
    const next = { ...cfg, hidden_domains: hidden.has(d) ? [...hidden].filter((x) => x !== d) : [...hidden, d] }
    setCfg(next); put('/api/scorecard-config', { config: next })
  }
  const toggleMetric = (m) => {
    const cur = new Set(shownMetrics)
    cur.has(m) ? cur.delete(m) : cur.add(m)
    const next = { ...cfg, metrics: METRICS.filter((x) => cur.has(x)) }
    setCfg(next); put('/api/scorecard-config', { config: next })
  }

  return (
    <div className="space-y-4">
      {/* KPI callouts */}
      <div className="flex flex-wrap gap-3">
        <Stat label="Mean time to detect" value={kpis.mttd_hours != null ? `${kpis.mttd_hours}h` : '–'}
          accent="text-sky-300" help={TIPS.mttd} />
        <Stat label="Mean time to resolve" value={kpis.mttr_hours != null ? `${kpis.mttr_hours}h` : '–'}
          accent="text-sky-300" help={TIPS.mttr} />
        <Stat label="Auto-remediated" value={fmtNum(kpis.auto_resolved)} accent="text-emerald-300"
          sub="Low/Medium tier, gated" help={TIPS.autoRemediated} />
        <Stat label="FTE hours released" value={fmtNum(kpis.fte_hours_released, 1)} accent="text-emerald-300"
          sub="simulated, 1.5h per auto-fix" help={TIPS.fteHours} />
        <Stat label="Incidents reaching reports" value={fmtNum(kpis.incidents_reaching_reports)}
          accent={kpis.incidents_reaching_reports > 0 ? 'text-orange-300' : 'text-emerald-300'}
          help={TIPS.incidentsReaching} />
        <Stat label="Open exceptions"
          value={Object.values(kpis.open_exceptions || {}).reduce((a, b) => a + b, 0)}
          sub={Object.entries(kpis.open_exceptions || {}).map(([k, v]) => `${v} ${k}`).join(' · ') || 'none'}
          help={TIPS.openExceptions} />
      </div>

      {/* configurable scorecards */}
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-1.5 text-sm font-semibold text-slate-300">
          Domain health scorecards <span className="text-slate-500 font-normal">— RDARR: accuracy · completeness · timeliness · adaptability</span>
          <Tip text={TIPS.scorecards} />
        </h2>
        <Btn kind="ghost" onClick={() => setShowCfg(!showCfg)}>
          <Settings2 size={13} className="inline -mt-0.5" /> Configure layout
        </Btn>
      </div>
      {showCfg && (
        <Card title="My scorecard layout (persisted)">
          <div className="flex flex-wrap gap-4 text-xs">
            <div>
              <div className="text-slate-400 mb-1">Domains</div>
              <div className="flex flex-wrap gap-2">
                {scorecards.map((c) => (
                  <label key={c.domain} className="flex items-center gap-1.5 cursor-pointer">
                    <input type="checkbox" checked={!hidden.has(c.domain)} onChange={() => toggleDomain(c.domain)} />
                    {c.domain}
                  </label>
                ))}
              </div>
            </div>
            <div>
              <div className="text-slate-400 mb-1">Metrics</div>
              <div className="flex flex-wrap gap-2">
                {METRICS.map((m) => (
                  <label key={m} className="flex items-center gap-1.5 cursor-pointer capitalize">
                    <input type="checkbox" checked={shownMetrics.includes(m)} onChange={() => toggleMetric(m)} />
                    {m}
                  </label>
                ))}
              </div>
            </div>
          </div>
        </Card>
      )}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {cards.map((c) => (
          <div key={c.domain} onClick={() => navigate('health', 'domain', c.domain)} role="button" tabIndex={0}
            onKeyDown={(e) => e.key === 'Enter' && navigate('health', 'domain', c.domain)}
            className="cursor-pointer rounded-xl transition-shadow hover:ring-1 hover:ring-sky-700"
            title={`Open ${c.domain}: datasets, rules run, exceptions`}>
          <Card title={c.domain}
            right={<div className="flex items-center gap-2">
              <span className="mono text-lg font-bold text-slate-100">{c.overall}</span>
              <StatusDot status={c.status} />
            </div>}>
            <div className="space-y-2">
              {shownMetrics.map((m) => <MetricBar key={m} label={m} value={c.metrics[m]} />)}
            </div>
            {c.sla && (
              <div className="mt-3 pt-2 border-t border-slate-800 flex items-center justify-between text-[11px]">
                <span className="text-slate-400">Freshness SLA {c.sla.deadline} · target {(c.sla.target * 100).toFixed(0)}%</span>
                <Badge className={c.sla.status === 'red' ? 'text-red-400 border-red-900 bg-red-950/50'
                  : c.sla.status === 'amber' ? 'text-amber-400 border-amber-900 bg-amber-950/50'
                    : 'text-emerald-400 border-emerald-900 bg-emerald-950/50'}>
                  budget burn {c.sla.budget_burn_pct}%
                </Badge>
              </div>
            )}
          </Card>
          </div>
        ))}
      </div>

      {/* SLA error budgets */}
      <Card title="Freshness SLAs & error budgets">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-slate-500 text-left">
              <th className="py-1 pr-3 font-medium">Dataset</th>
              <th className="py-1 pr-3 font-medium">Domain</th>
              <th className="py-1 pr-3 font-medium">Deadline</th>
              <th className="py-1 pr-3 font-medium">
                <Tip text={TIPS.slaTarget}><span className="border-b border-dotted border-slate-700">Target</span></Tip>
              </th>
              <th className="py-1 pr-3 font-medium">Days evaluated</th>
              <th className="py-1 pr-3 font-medium">Misses</th>
              <th className="py-1 pr-3 font-medium w-56">
                <Tip text={TIPS.budgetBurn}><span className="border-b border-dotted border-slate-700">Error budget burn</span></Tip>
              </th>
            </tr>
          </thead>
          <tbody>
            {(slas || []).map((s) => (
              <tr key={s.sla_id} className="border-t border-slate-800/70">
                <td className="py-1.5 pr-3 mono text-slate-300">{s.dataset}</td>
                <td className="py-1.5 pr-3">{s.domain}</td>
                <td className="py-1.5 pr-3 mono">{s.deadline}</td>
                <td className="py-1.5 pr-3 mono">{(s.target * 100).toFixed(0)}%</td>
                <td className="py-1.5 pr-3 mono">{s.days_evaluated}</td>
                <td className={`py-1.5 pr-3 mono font-bold ${s.misses ? 'text-orange-300' : 'text-slate-400'}`}>{s.misses}</td>
                <td className="py-1.5 pr-3">
                  <div className="flex items-center gap-2">
                    <div className="flex-1 h-1.5 bg-slate-800 rounded-full overflow-hidden">
                      <div className={`h-full ${s.status === 'red' ? 'bg-red-500' : s.status === 'amber' ? 'bg-amber-500' : 'bg-emerald-500'}`}
                        style={{ width: `${Math.min(s.budget_burn_pct, 100)}%` }} />
                    </div>
                    <span className="mono text-slate-300 w-16 text-right">
                      {s.budget_burn_pct}%{s.budget_exhausted ? ' ⚠' : ''}
                    </span>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}
