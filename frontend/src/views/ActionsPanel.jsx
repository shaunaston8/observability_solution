import { useEffect, useState } from 'react'
import { Check, PencilLine, Scale, X } from 'lucide-react'
import { api, post, SEV_COLOR, TIER_COLOR, usePoll } from '../api'
import { Badge, Btn, Card, Empty, Tip } from '../components/ui'
import { openException } from '../router'
import { TIPS } from '../tooltips'

function ProposedCard({ e, refetch, onOpen, approver }) {
  const [busy, setBusy] = useState(false)
  const [modifying, setModifying] = useState(false)
  const [alt, setAlt] = useState('')
  const permitted = (e.action_evaluation?.permitted || []).filter((a) => a !== e.selected_action)
  const act = async (path, body) => {
    setBusy(true)
    try { await post(path, body); refetch() }
    catch (err) { alert(err.message) }
    finally { setBusy(false) }
  }
  const rs = e.risk_score
  const isCritical = e.risk_tier === 'Critical'
  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
      <div className="flex items-center gap-2 flex-wrap">
        <Tip text={TIPS.tier}><Badge className={TIER_COLOR[e.risk_tier]}>{e.risk_tier?.toUpperCase()}</Badge></Tip>
        <Tip text={TIPS.severity}><Badge className={SEV_COLOR[e.severity]}>{e.severity}</Badge></Tip>
        <Badge className={e.kind === 'agent' ? 'text-fuchsia-300 border-fuchsia-950 bg-fuchsia-950/40'
          : 'text-slate-300 border-slate-700 bg-slate-800/70'}>{e.kind === 'agent' ? 'AI agent' : 'data'}</Badge>
        <button className="mono text-[11px] text-sky-400 hover:underline ml-auto" onClick={() => onOpen(e.exception_id)}>
          {e.exception_id} →
        </button>
      </div>
      <div className="text-sm text-slate-200 font-medium">{e.title}</div>
      <div className="text-xs">
        <span className="text-slate-500">Proposed action: </span>
        <span className="mono font-semibold text-sky-300">{e.selected_action}</span>
      </div>
      {e.diagnosis?.rationale && (
        <div className="text-[11px] text-slate-400 leading-relaxed border-l-2 border-slate-700 pl-2">
          <b className="text-slate-300">Rationale ({e.diagnosis.source === 'llm' ? 'LLM' : 'rule engine'},
          cites {e.diagnosis.cited_runbook_id}):</b> {e.diagnosis.rationale}
        </div>
      )}
      {rs && (
        <div className="text-[10px] text-slate-500 flex flex-wrap gap-x-3">
          {Object.entries(rs.dimensions).map(([k, v]) => (
            <span key={k}>{k.replaceAll('_', ' ')}: <b className="text-slate-300 mono">{v.score ?? '·'}</b></span>
          ))}
          <span>total: <b className="text-slate-200 mono">{rs.total}</b></span>
        </div>
      )}
      {isCritical && (
        <div className="text-[11px] text-red-300">
          Critical tier: recommend only — human-initiated with <Tip text={TIPS.fourEyes}>
            <span className="border-b border-dotted border-red-900 font-semibold">two distinct approvers (four-eyes)</span>
          </Tip> (SR 11-7 effective challenge).
        </div>
      )}
      {(e.approvals?.length ?? 0) > 0 && (
        <div className="text-[11px] text-sky-300">
          Approvals: {e.approvals.map((a) => a.approver).join(', ')} — {e.approvals.length} of {e.approvals_required} recorded
          {e.approvals.length < e.approvals_required && ' · awaiting a different approver'}
        </div>
      )}
      <div className="flex items-center gap-2 pt-1">
        <Btn kind="success" disabled={busy} onClick={() => act(`/api/exceptions/${e.exception_id}/approve`, { approver })}>
          <Check size={13} className="inline -mt-0.5" /> {e.approvals_required > 1
            ? `Approve (${(e.approvals?.length ?? 0) + 1} of ${e.approvals_required})` : 'Approve & execute'}
        </Btn>
        <Btn kind="danger" disabled={busy}
          onClick={() => act(`/api/exceptions/${e.exception_id}/reject`, { reason: 'rejected by approver' })}>
          <X size={13} className="inline -mt-0.5" /> Reject
        </Btn>
        <Btn disabled={busy || permitted.length === 0} onClick={() => setModifying(!modifying)}>
          <PencilLine size={13} className="inline -mt-0.5" /> Modify
        </Btn>
        {modifying && (
          <>
            <select className="bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1.5"
              value={alt} onChange={(ev) => setAlt(ev.target.value)}>
              <option value="">choose a different permitted action…</option>
              {permitted.map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
            <Btn kind="primary" disabled={!alt || busy}
              onClick={() => act(`/api/exceptions/${e.exception_id}/modify`, { action_id: alt }).then(() => setModifying(false))}>
              Apply
            </Btn>
          </>
        )}
      </div>
      <div className="text-[10px] text-slate-600">
        Modify offers only actions whose preconditions passed — never free text.
      </div>
    </div>
  )
}

function WhatIfSimulator() {
  const [tiers, setTiers] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { api('/api/gating/config').then((c) => setTiers(c.tiers)) }, [])
  if (!tiers) return null
  const set = (k, v) => { setTiers({ ...tiers, [k]: v }); setResult(null) }
  const simulate = async () => {
    setBusy(true)
    try { setResult(await post('/api/gating/simulate', { tiers })) }
    finally { setBusy(false) }
  }
  const num = 'bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1.5 w-20 mono'
  return (
    <Card title="Gating what-if simulator - test a threshold change before touching config" help={TIPS.whatIf}>
      <div className="flex flex-wrap items-end gap-3 text-xs">
        {['low_max', 'medium_max', 'high_max'].map((k) => (
          <label key={k}>
            <div className="text-slate-400 mb-1">{k.replace('_max', '')} &le;</div>
            <input className={num} type="number" step="1" value={tiers[k]}
              onChange={(e) => set(k, Number(e.target.value))} />
          </label>
        ))}
        <Btn kind="primary" onClick={simulate} disabled={busy}>
          <Scale size={13} className="inline -mt-0.5" /> {busy ? 'Simulating\u2026' : 'Simulate against this session'}
        </Btn>
      </div>
      {result && (
        <div className="mt-3 space-y-2 text-xs">
          <div className="flex flex-wrap gap-2">
            <Badge className="text-slate-300 border-slate-700 bg-slate-800/70">
              {result.summary.evaluated} gated actions replayed
            </Badge>
            <Badge className={result.summary.changed ? 'text-sky-300 border-sky-900 bg-sky-950/50'
              : 'text-emerald-300 border-emerald-900 bg-emerald-950/50'}>
              {result.summary.changed} tier change(s)
            </Badge>
            <Badge className="text-orange-300 border-orange-900 bg-orange-950/50">
              {result.summary.more_oversight} would need MORE human oversight
            </Badge>
            <Badge className="text-emerald-300 border-emerald-900 bg-emerald-950/50">
              {result.summary.less_oversight} would need less
            </Badge>
          </div>
          {result.changes.length > 0 && (
            <table className="w-full">
              <thead><tr className="text-slate-500 text-left">
                {['exception', 'action', 'score', 'tier now', '', 'tier proposed'].map((h, i) => (
                  <th key={i} className="py-1 pr-3 font-medium">{h}</th>))}
              </tr></thead>
              <tbody>
                {result.changes.map((c) => (
                  <tr key={c.exception_id} className="border-t border-slate-800/60">
                    <td className="py-1 pr-3 mono text-slate-400">{c.exception_id}</td>
                    <td className="py-1 pr-3 mono text-sky-300">{c.action}</td>
                    <td className="py-1 pr-3 mono">{c.score}</td>
                    <td className="py-1 pr-3"><Badge className={TIER_COLOR[c.tier_before]}>{c.tier_before}</Badge></td>
                    <td className="py-1 pr-1 text-slate-500">&rarr;</td>
                    <td className="py-1 pr-3"><Badge className={TIER_COLOR[c.tier_after]}>{c.tier_after}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div className="text-[10px] text-slate-600">
            Read-only simulation. To apply, edit config/risk_gating.yaml - gating changes need no code.
          </div>
        </div>
      )}
    </Card>
  )
}

export default function ActionsPanel() {
  const [all, refetch] = usePoll('/api/exceptions', 2000)
  const [approver, setApprover] = useState('credit.officer.1')
  const proposed = (all || []).filter((e) => e.state === 'AWAITING_APPROVAL')
  const autonomous = (all || []).filter((e) => e.auto === 1)
  const escalated = (all || []).filter((e) => ['ESCALATED', 'ROLLBACK'].includes(e.state))

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 flex-wrap">
        <h2 className="text-sm font-semibold text-slate-300">Agentic actions
          <span className="text-slate-500 font-normal"> — risk-gated human-in-the-loop controls. Low/Medium execute autonomously; High/Critical hold for challenge &amp; approval.</span>
        </h2>
        <label className="ml-auto flex items-center gap-1.5 text-xs text-slate-400">
          <Tip text={TIPS.fourEyes}><span className="border-b border-dotted border-slate-700">Approving as</span></Tip>
          <input className="bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1.5 w-40"
            value={approver} onChange={(e) => setApprover(e.target.value)} />
        </label>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        <div className="space-y-3">
          <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.12em] text-orange-300">
            Proposed — awaiting approval ({proposed.length}) <Tip text={TIPS.proposed} />
          </div>
          {proposed.map((e) => <ProposedCard key={e.exception_id} e={e} refetch={refetch} onOpen={openException} approver={approver} />)}
          {proposed.length === 0 && <Card><Empty>Nothing awaiting approval.</Empty></Card>}
          {escalated.length > 0 && (
            <>
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.12em] text-red-400 pt-2">
                Escalated for manual review ({escalated.length}) <Tip text={TIPS.escalated} />
              </div>
              {escalated.map((e) => (
                <div key={e.exception_id} className="bg-red-950/20 border border-red-950 rounded-xl p-3 text-xs">
                  <button className="mono text-red-300 hover:underline" onClick={() => openException(e.exception_id)}>{e.exception_id}</button>
                  <span className="text-slate-400 ml-2">{e.title}</span>
                </div>
              ))}
            </>
          )}
        </div>
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.12em] text-emerald-300">
            Executed autonomously ({autonomous.length}) <Tip text={TIPS.autonomous} />
          </div>
          {autonomous.map((e) => (
            <div key={e.exception_id} className="bg-slate-900/70 border border-slate-800 rounded-xl p-3">
              <div className="flex items-center gap-2 text-xs">
                <Badge className={TIER_COLOR[e.risk_tier]}>{e.risk_tier}</Badge>
                <span className="mono font-semibold text-emerald-300">{e.selected_action}</span>
                <span className={`ml-auto font-bold ${e.state === 'RESOLVED' ? 'text-emerald-400' : 'text-slate-300'}`}>{e.state}</span>
              </div>
              <button className="text-[11px] text-slate-400 mt-1 hover:text-slate-200 text-left" onClick={() => openException(e.exception_id)}>
                {e.title}
              </button>
              {e.risk_tier === 'Medium' && (
                <div className="text-[10px] text-sky-400/80 mt-1">flagged for retrospective review</div>
              )}
            </div>
          ))}
          {autonomous.length === 0 && <Card><Empty>No autonomous executions yet.</Empty></Card>}
        </div>
      </div>
      <WhatIfSimulator />
    </div>
  )
}
