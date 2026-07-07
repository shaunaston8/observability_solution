import { useEffect, useState } from 'react'
import { ArrowLeft, BookOpenText, Check, GitBranch, PencilLine, Save, ShieldCheck, X } from 'lucide-react'
import { api, del, post, relSim, SEV_COLOR, STATE_COLOR, TIER_COLOR, usePoll } from '../api'
import { Badge, Btn, Card, Empty, Tip } from '../components/ui'
import LineageGraph from '../components/LineageGraph'
import { navigate, openException } from '../router'
import { TIPS } from '../tooltips'

const SEV_ACCENT = {
  low: 'border-l-sky-700', medium: 'border-l-amber-600',
  high: 'border-l-orange-500', critical: 'border-l-red-500',
}

export function DiagnosisCard({ exc }) {
  const d = exc.diagnosis
  if (!d) return <Card title="Diagnosis"><Empty>Diagnosis pending…</Empty></Card>
  return (
    <Card title="Diagnosis"
      right={<div className="flex gap-1.5">
        {d.data_minimised && (
          <Tip text={TIPS.masked}>
            <Badge className="text-emerald-300 border-emerald-900 bg-emerald-950/50">
              <ShieldCheck size={11} /> DATA MINIMISED BEFORE LLM
            </Badge>
          </Tip>
        )}
        <Tip text={TIPS.diagnosisSource}>
          <Badge className="text-slate-300 border-slate-700 bg-slate-800/70">
            {d.source === 'llm' ? `LIVE LLM${d.cache_hit ? ' (CACHED)' : ''}` : 'RULE-BASED ENGINE'}
          </Badge>
        </Tip>
        <Tip text={TIPS.confidence}>
          <Badge className={d.confidence === 'high' ? 'text-emerald-300 border-emerald-900 bg-emerald-950/50'
            : d.confidence === 'medium' ? 'text-sky-300 border-sky-900 bg-sky-950/50'
              : 'text-amber-300 border-amber-900 bg-amber-950/50'}>
            CONFIDENCE {String(d.confidence || '').toUpperCase()}
          </Badge>
        </Tip>
      </div>}>
      <p className="text-sm text-slate-200 leading-relaxed">{d.root_cause}</p>
      {d.rationale && <p className="text-xs text-slate-400 mt-2 leading-relaxed">{d.rationale}</p>}
      {exc.cited_runbook && (
        <div className="mt-3 border border-sky-950 bg-sky-950/30 rounded-lg p-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-sky-300 mb-1">
            <BookOpenText size={13} /> Cited runbook {exc.cited_runbook.runbook_id}
            <Tip text={TIPS.runbook} />
          </div>
          <div className="text-[11px] text-slate-400 leading-relaxed">
            <b className="text-slate-300">Past resolution:</b> {exc.cited_runbook.past_resolution}
          </div>
          <div className="text-[10px] text-slate-500 mt-1">
            affected systems: {exc.cited_runbook.affected_systems.join(', ')}
            {d.retrieved && <> · retrieved via BM25: {d.retrieved.join(', ')}</>}
          </div>
        </div>
      )}
      {d.raw_rejected_suggestion && (
        <div className="mt-2 text-[11px] text-red-300">
          Out-of-set selection "{d.raw_rejected_suggestion}" was rejected by the constrained-selection validator and logged for review.
        </div>
      )}
      {d.fallback_reason && (
        <div className="mt-2 text-[11px] text-amber-300">API unreachable — served by rule-based fallback.</div>
      )}
    </Card>
  )
}

export function ActionEvaluation({ exc }) {
  const ev = exc.action_evaluation
  if (!ev) return null
  return (
    <Card title="Action catalogue evaluation — the AI selects from actions we defined; it cannot invent a fix" help={TIPS.actionEval}>
      <div className="space-y-2">
        {ev.evaluations.map((a) => (
          <div key={a.action_id} className={`rounded-lg border p-2.5 ${
            a.action_id === exc.selected_action ? 'border-sky-800 bg-sky-950/30'
              : a.permitted ? 'border-slate-800 bg-slate-900/40' : 'border-slate-800 bg-slate-950/60 opacity-75'}`}>
            <div className="flex items-center gap-2">
              <Badge className={a.permitted ? 'text-emerald-300 border-emerald-900 bg-emerald-950/50'
                : 'text-red-300 border-red-900 bg-red-950/40'}>
                {a.permitted ? 'PERMITTED' : 'BLOCKED'}
              </Badge>
              <span className="mono text-xs font-semibold text-slate-200">{a.action_id}</span>
              {a.action_id === exc.selected_action && (
                <Badge className="text-sky-300 border-sky-800 bg-sky-950/60">SELECTED</Badge>
              )}
              <span className="ml-auto text-[10px] text-slate-500">
                {a.reversible ? `reversible · rollback: ${a.rollback_procedure}` : 'IRREVERSIBLE'}
              </span>
            </div>
            <div className="text-[11px] text-slate-400 mt-1">{a.description}</div>
            {a.preconditions.length > 0 && (
              <div className="mt-1.5 space-y-0.5">
                {a.preconditions.map((p) => (
                  <div key={p.predicate} className="text-[11px] flex gap-1.5">
                    <span className={p.passed ? 'text-emerald-400' : 'text-red-400'}>{p.passed ? '✓' : '✗'}</span>
                    <span className="mono text-slate-400">{p.predicate}</span>
                    <span className="text-slate-500">— {p.reason}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </Card>
  )
}

export function RiskScore({ exc }) {
  const rs = exc.risk_score
  if (!rs) return null
  return (
    <Card title="Risk-tier scoring (config/risk_gating.yaml)" help={TIPS.riskScore}
      right={<Badge className={TIER_COLOR[rs.tier]}>{rs.tier.toUpperCase()} · SCORE {rs.total}</Badge>}>
      <div className="space-y-1">
        {Object.entries(rs.dimensions).map(([k, v]) => (
          <div key={k} className="flex items-center gap-2 text-[11px]">
            <span className="w-44 text-slate-400">{k.replaceAll('_', ' ')}</span>
            <span className="mono font-bold text-slate-200 w-6">{v.score ?? '—'}</span>
            <span className="text-slate-500">{v.reason}</span>
          </div>
        ))}
      </div>
    </Card>
  )
}

function Lineage({ exc }) {
  if (!exc.lineage_graph?.nodes?.length && !exc.lineage?.length) return null
  return (
    <Card title="Lineage & blast radius — source → datasets → report → consuming agents" help={TIPS.lineageGraph}>
      {exc.lineage_graph?.nodes?.length
        ? <LineageGraph graph={exc.lineage_graph} />
        : (
          <div className="flex flex-wrap items-center gap-1.5">
            {exc.lineage.map((n, i) => (
              <span key={i} className="flex items-center gap-1.5">
                <span className="px-2.5 py-1 rounded-lg bg-slate-800/80 border border-slate-700 text-[11px] text-slate-200">{n}</span>
                {i < exc.lineage.length - 1 && <GitBranch size={12} className="text-slate-600 rotate-90" />}
              </span>
            ))}
          </div>
        )}
      {exc.detail?.upstream_exception_fingerprint && (
        <div className="mt-2 text-[11px] text-sky-300">
          Linked upstream data break:{' '}
          {exc.upstream_exception_id ? (
            <button className="mono underline decoration-dotted hover:text-sky-200"
              onClick={() => openException(exc.upstream_exception_id)}>
              {exc.upstream_exception_id}
            </button>
          ) : <span className="mono">{exc.detail.upstream_exception_fingerprint}</span>}
          {' '}— one platform traced a data break into AI degradation.
        </div>
      )}
    </Card>
  )
}

/** In-place governance: approve/reject/modify directly on the drilldown. */
function ApprovalBar({ exc, refetch }) {
  const [approver, setApprover] = useState('credit.officer.1')
  const [busy, setBusy] = useState(false)
  const [modifying, setModifying] = useState(false)
  const [alt, setAlt] = useState('')
  if (exc.state !== 'AWAITING_APPROVAL') return null
  const permitted = (exc.action_evaluation?.permitted || []).filter((a) => a !== exc.selected_action)
  const act = async (path, body) => {
    setBusy(true)
    try { await post(path, body); refetch() }
    catch (err) { alert(err.message) }
    finally { setBusy(false) }
  }
  return (
    <div className="rounded-xl border border-orange-900/70 bg-orange-950/15 p-3 flex items-center gap-2 flex-wrap">
      <Badge className="text-orange-300 border-orange-900 bg-orange-950/50">AWAITING APPROVAL</Badge>
      <span className="text-xs text-slate-300">
        Proposed: <span className="mono font-semibold text-sky-300">{exc.selected_action}</span>
      </span>
      {(exc.approvals?.length ?? 0) > 0 && (
        <span className="text-[11px] text-sky-300">
          {exc.approvals.length} of {exc.approvals_required} approvals ({exc.approvals.map((a) => a.approver).join(', ')})
        </span>
      )}
      <div className="ml-auto flex items-center gap-2">
        <label className="flex items-center gap-1.5 text-[11px] text-slate-400">
          <Tip text={TIPS.fourEyes}><span className="border-b border-dotted border-slate-700">as</span></Tip>
          <input className="bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1 w-32"
            value={approver} onChange={(e) => setApprover(e.target.value)} />
        </label>
        <Btn kind="success" disabled={busy}
          onClick={() => act(`/api/exceptions/${exc.exception_id}/approve`, { approver })}>
          <Check size={13} className="inline -mt-0.5" /> {exc.approvals_required > 1
            ? `Approve (${(exc.approvals?.length ?? 0) + 1} of ${exc.approvals_required})` : 'Approve & execute'}
        </Btn>
        <Btn kind="danger" disabled={busy}
          onClick={() => act(`/api/exceptions/${exc.exception_id}/reject`, { actor: approver, reason: 'rejected by approver' })}>
          <X size={13} className="inline -mt-0.5" /> Reject
        </Btn>
        <Btn disabled={busy || permitted.length === 0} onClick={() => setModifying(!modifying)}>
          <PencilLine size={13} className="inline -mt-0.5" /> Modify
        </Btn>
        {modifying && (
          <>
            <select className="bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1"
              value={alt} onChange={(ev) => setAlt(ev.target.value)}>
              <option value="">different permitted action…</option>
              {permitted.map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
            <Btn kind="primary" disabled={!alt || busy}
              onClick={() => act(`/api/exceptions/${exc.exception_id}/modify`, { action_id: alt, actor: approver }).then(() => setModifying(false))}>
              Apply
            </Btn>
          </>
        )}
      </div>
    </div>
  )
}

export function ExceptionDetail({ id, onBack }) {
  const [exc, refetch] = usePoll(`/api/exceptions/${id}`, 2000)
  const back = onBack || (() => navigate('exceptions'))
  if (!exc) return null
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 flex-wrap">
        <Btn kind="ghost" onClick={back}><ArrowLeft size={13} className="inline -mt-0.5" /> Feed</Btn>
        <span className="mono text-xs text-slate-500">{exc.exception_id}</span>
        <Tip text={TIPS.severity}><Badge className={SEV_COLOR[exc.severity]}>{exc.severity.toUpperCase()}</Badge></Tip>
        <Tip text={TIPS.kind}><Badge className="text-slate-300 border-slate-700 bg-slate-800/70">{exc.kind === 'agent' ? 'AI AGENT' : 'DATA'}</Badge></Tip>
        {exc.risk_tier && <Tip text={TIPS.tier}><Badge className={TIER_COLOR[exc.risk_tier]}>TIER {exc.risk_tier.toUpperCase()}</Badge></Tip>}
        <Tip text={TIPS.state}><span className={`text-xs font-bold ${STATE_COLOR[exc.state]}`}>{exc.state}</span></Tip>
      </div>
      <h2 className="text-base font-semibold text-slate-100">{exc.title}</h2>
      <ApprovalBar exc={exc} refetch={refetch} />
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3 items-start">
        <div className="space-y-3">
          <DiagnosisCard exc={exc} />
          <Lineage exc={exc} />
          <Card title={`Affected records (${exc.detail?.records?.length ?? 0})`}>
            <div className="max-h-40 overflow-y-auto flex flex-wrap gap-1">
              {(exc.detail?.records || []).slice(0, 120).map((r, i) => (
                <span key={i} className="mono text-[10px] px-1.5 py-0.5 bg-slate-800/70 rounded border border-slate-800 text-slate-400">{String(r)}</span>
              ))}
            </div>
            {exc.detail?.financial_amount > 0 && (
              <div className="text-[11px] text-slate-400 mt-2">
                Financial impact: <span className="mono text-slate-200">{Number(exc.detail.financial_amount).toLocaleString()}</span>
                {exc.detail.rwa_impact && <> · RWA impact <span className="mono text-orange-300">{Number(exc.detail.rwa_impact).toLocaleString()}</span></>}
              </div>
            )}
            {exc.detail?.contract_diff && (
              <div className="mt-2 border border-amber-950 bg-amber-950/20 rounded-lg p-2 text-[11px]">
                <div className="font-semibold text-amber-300 mb-1">Contract violation — old vs new</div>
                <div className="text-slate-400">contract v{exc.detail.contract_diff.contract_version} expects:{' '}
                  <span className="mono">{exc.detail.contract_diff.expected_columns?.join(', ')}</span></div>
                <div className="text-slate-400">batch delivered:{' '}
                  <span className="mono">{exc.detail.contract_diff.received_columns?.join(', ')}</span></div>
                <div className="mt-1">
                  <span className="text-red-300">missing: {exc.detail.contract_diff.missing?.join(', ') || '—'}</span>{' · '}
                  <span className="text-amber-300">unexpected: {exc.detail.contract_diff.unexpected?.join(', ') || '—'}</span>
                </div>
              </div>
            )}
          </Card>
        </div>
        <div className="space-y-3">
          <ActionEvaluation exc={exc} />
          <RiskScore exc={exc} />
          <Card title="Lifecycle (hash-chained state machine)" help={TIPS.lifecycle}>
            <div className="space-y-1 max-h-56 overflow-y-auto">
              {(exc.transitions || []).map((t, i) => (
                <div key={i} className="text-[11px] flex gap-2">
                  <span className="mono text-slate-500 shrink-0">{t.ts?.slice(5, 16)}</span>
                  <span className="mono text-sky-300 shrink-0">{t.event_type}</span>
                  <span className="text-slate-400">
                    {t.payload.from && `${t.payload.from} → ${t.payload.to} · `}
                    {t.payload.reason || t.payload.after || ''}
                  </span>
                  <span className="ml-auto text-slate-600 shrink-0">{t.actor}</span>
                </div>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}

function IncidentsStrip() {
  const [incidents] = usePoll('/api/incidents', 3000)
  if (!incidents?.length) return null
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.12em] text-slate-400">
        Correlated incidents ({incidents.length}) <Tip text={TIPS.incidents} />
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-2">
        {incidents.map((inc) => (
          <div key={inc.incident_id} className={`rounded-xl border p-3 ${
            inc.status === 'open' ? 'border-orange-900/70 bg-orange-950/10' : 'border-slate-800 bg-slate-900/60'}`}>
            <div className="flex items-center gap-2 text-xs">
              <span className="mono font-bold text-slate-200">{inc.incident_id}</span>
              <Badge className={SEV_COLOR[inc.severity]}>{inc.severity}</Badge>
              <Badge className={inc.status === 'open'
                ? 'text-orange-300 border-orange-900 bg-orange-950/50'
                : 'text-emerald-300 border-emerald-900 bg-emerald-950/50'}>
                {inc.status.toUpperCase()}{inc.status === 'open' ? ` · ${inc.open_count} OPEN` : ''}
              </Badge>
              {inc.spans_data_and_ai && (
                <Badge className="text-fuchsia-300 border-fuchsia-950 bg-fuchsia-950/40">DATA ↔ AI</Badge>
              )}
              <span className="ml-auto mono text-slate-600">{inc.first_detected?.slice(5, 16)}</span>
            </div>
            <div className="text-xs text-slate-300 mt-1.5 truncate">{inc.title}</div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {inc.members.map((m) => (
                <button key={m.exception_id} onClick={() => openException(m.exception_id)}
                  className="flex items-center gap-1.5 px-2 py-1 rounded-lg border border-slate-700 bg-slate-800/70
                    hover:border-sky-700 text-[10px]">
                  <span className={`w-1.5 h-1.5 rounded-full ${
                    ['RESOLVED', 'REJECTED', 'SUPPRESSED'].includes(m.state) ? 'bg-emerald-400' : 'bg-orange-400'}`} />
                  <span className="mono text-slate-300">{m.break_type}</span>
                  <span className="text-slate-500">{m.state}</span>
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

const COLUMNS = ['severity', 'kind', 'break_type', 'source', 'state', 'tier', 'detected']
const TERMINAL = ['RESOLVED', 'REJECTED', 'SUPPRESSED']
const TABS = [
  { id: 'approval', label: 'Needs approval', match: (e) => e.state === 'AWAITING_APPROVAL' },
  { id: 'open', label: 'Open', match: (e) => !TERMINAL.includes(e.state) },
  { id: 'resolved', label: 'Resolved', match: (e) => TERMINAL.includes(e.state) },
  { id: 'all', label: 'All', match: () => true },
]

export default function ExceptionsView({ params = [] }) {
  const [filters, setFilters] = useState({ kind: '', severity: '', tab: 'open' })
  const [views, setViews] = useState([])
  const [viewName, setViewName] = useState('')
  const q = new URLSearchParams()
  if (filters.kind) q.set('kind', filters.kind)
  if (filters.severity) q.set('severity', filters.severity)
  const [excs] = usePoll(`/api/exceptions?${q.toString()}`, 2000, [filters.kind, filters.severity])
  const [replay] = usePoll('/api/replay/state', 5000)

  const loadViews = () => api('/api/views?view=exceptions').then(setViews)
  useEffect(() => { loadViews() }, [])

  if (params[0]) return <ExceptionDetail id={params[0]} />

  const saveView = async () => {
    if (!viewName) return
    await post('/api/views', { view: 'exceptions', name: viewName, config: filters })
    setViewName(''); loadViews()
  }

  const tab = TABS.find((t) => t.id === filters.tab) || TABS[1]
  const rows = (excs || []).filter(tab.match)
  const counts = Object.fromEntries(TABS.map((t) => [t.id, (excs || []).filter(t.match).length]))

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 flex-wrap">
        <h2 className="text-sm font-semibold text-slate-300">Unified exceptions feed
          <span className="text-slate-500 font-normal"> — data breaks and AI-agent degradation, one pane of glass</span></h2>
        <div className="ml-auto flex items-center gap-2">
          <select className="bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1.5"
            value={filters.kind} onChange={(e) => setFilters({ ...filters, kind: e.target.value })}>
            <option value="">all sources</option>
            <option value="data">data breaks</option>
            <option value="agent">agent degradation</option>
          </select>
          <select className="bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1.5"
            value={filters.severity} onChange={(e) => setFilters({ ...filters, severity: e.target.value })}>
            <option value="">all severities</option>
            {['critical', 'high', 'medium', 'low'].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <input value={viewName} onChange={(e) => setViewName(e.target.value)} placeholder="save view as…"
            className="bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1.5 w-28" />
          <Btn onClick={saveView} disabled={!viewName}><Save size={12} className="inline -mt-0.5" /></Btn>
        </div>
      </div>
      {views.length > 0 && (
        <div className="flex gap-1.5 flex-wrap items-center text-xs">
          <span className="text-slate-500">Saved views:</span>
          {views.map((v) => (
            <span key={v.id} className="flex items-center gap-1 px-2 py-0.5 rounded-full border border-slate-700 bg-slate-800/70">
              <button className="text-sky-300 hover:text-sky-200" onClick={() => setFilters({ tab: 'open', ...v.config })}>{v.name}</button>
              <button className="text-slate-600 hover:text-red-400" onClick={() => del(`/api/views/${v.id}`).then(loadViews)}>×</button>
            </span>
          ))}
        </div>
      )}
      <IncidentsStrip />
      <div className="flex items-center gap-1 border-b border-slate-800">
        {TABS.map((t) => (
          <button key={t.id} onClick={() => setFilters({ ...filters, tab: t.id })}
            className={`px-3 py-1.5 text-xs font-semibold rounded-t-lg border-b-2 -mb-px transition-colors ${
              filters.tab === t.id ? 'text-sky-300 border-sky-500 bg-slate-900/60'
                : 'text-slate-500 border-transparent hover:text-slate-300'}`}>
            {t.label} <span className="mono text-[10px] opacity-70">{counts[t.id] ?? 0}</span>
          </button>
        ))}
      </div>
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-slate-500 text-left border-b border-slate-800 bg-slate-900">
              {COLUMNS.map((c) => {
                const tips = { severity: TIPS.severity, kind: TIPS.kind, state: TIPS.state, tier: TIPS.tier }
                return (
                  <th key={c} className="py-2 px-3 font-medium capitalize">
                    {tips[c]
                      ? <Tip text={tips[c]}><span className="border-b border-dotted border-slate-700">{c}</span></Tip>
                      : c}
                  </th>)
              })}
              <th className="py-2 px-3 font-medium">title</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.exception_id} onClick={() => openException(e.exception_id)}
                className={`border-b border-slate-800/50 border-l-2 ${SEV_ACCENT[e.severity] || 'border-l-transparent'}
                  hover:bg-slate-800/40 cursor-pointer`}>
                <td className="py-1.5 px-3"><Badge className={SEV_COLOR[e.severity]}>{e.severity}</Badge></td>
                <td className="py-1.5 px-3">
                  <Badge className={e.kind === 'agent' ? 'text-fuchsia-300 border-fuchsia-950 bg-fuchsia-950/40'
                    : 'text-slate-300 border-slate-700 bg-slate-800/70'}>
                    {e.kind === 'agent' ? 'AI agent' : 'data'}
                  </Badge>
                </td>
                <td className="py-1.5 px-3 mono text-slate-400">{e.break_type}</td>
                <td className="py-1.5 px-3 mono text-slate-400">{e.source}</td>
                <td className={`py-1.5 px-3 font-bold ${STATE_COLOR[e.state]}`}>{e.state}</td>
                <td className="py-1.5 px-3">{e.risk_tier && <Badge className={TIER_COLOR[e.risk_tier]}>{e.risk_tier}</Badge>}</td>
                <td className="py-1.5 px-3 mono text-slate-500" title={e.detected_at}>
                  {relSim(e.detected_at, replay?.sim_time) || e.detected_at?.slice(5, 16)}
                </td>
                <td className="py-1.5 px-3 text-slate-300 max-w-lg truncate">{e.title}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr><td colSpan={8}><Empty>Nothing in "{tab.label}" — all clear.</Empty></td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
