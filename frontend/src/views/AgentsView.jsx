import { useState } from 'react'
import { ArrowLeft, Eye, FlaskConical, TrendingUp } from 'lucide-react'
import {
  CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer,
  Scatter, ScatterChart, Tooltip, XAxis, YAxis,
} from 'recharts'
import { fmtMoney, fmtPct, post, usePoll } from '../api'
import { navigate } from '../router'
import { Badge, Btn, Card, Empty, Tip } from '../components/ui'
import { TIPS } from '../tooltips'

const HEALTH_BADGE = {
  healthy: 'text-emerald-400 border-emerald-900 bg-emerald-950/50',
  degraded: 'text-orange-400 border-orange-900 bg-orange-950/50',
  paused: 'text-red-400 border-red-900 bg-red-950/60',
}

const chartTip = { contentStyle: { background: '#0f172a', border: '1px solid #1e293b', borderRadius: 8, fontSize: 11 } }

function FleetTile({ a, onOpen }) {
  return (
    <button onClick={() => onOpen(a.agent_id)}
      className="text-left bg-slate-900/70 border border-slate-800 rounded-xl p-4 hover:border-sky-800 transition-colors">
      <div className="flex items-center justify-between mb-1">
        <div className="font-semibold text-slate-100 text-sm">{a.agent_name}</div>
        <Badge className={HEALTH_BADGE[a.health]}>{a.health.toUpperCase()}</Badge>
      </div>
      <div className="text-[11px] text-slate-500 mb-3 leading-snug min-h-[30px]">{a.description}</div>
      <div className="grid grid-cols-3 gap-2 text-center">
        <div><div className="mono text-sm font-bold text-slate-200">{fmtPct(a.success_rate)}</div>
          <Tip text={TIPS.successRate}><span className="text-[10px] text-slate-500 border-b border-dotted border-slate-700">success</span></Tip></div>
        <div><div className={`mono text-sm font-bold ${a.override_rate > 0.15 ? 'text-orange-300' : 'text-slate-200'}`}>{fmtPct(a.override_rate)}</div>
          <Tip text={TIPS.overrideRate}><span className="text-[10px] text-slate-500 border-b border-dotted border-slate-700">override</span></Tip></div>
        <div><div className="mono text-sm font-bold text-slate-200">${a.cost_today?.toFixed(2) ?? '–'}</div>
          <Tip text={TIPS.costToday}><span className="text-[10px] text-slate-500 border-b border-dotted border-slate-700">cost today</span></Tip></div>
      </div>
      <div className="flex items-center justify-between mt-3 pt-2 border-t border-slate-800 text-[11px]">
        <Tip text={TIPS.latency}><span className="text-slate-500">{a.runs} runs · p95 {a.latency_p95}ms</span></Tip>
        {a.drift && (
          <Tip text={TIPS.drift}>
            <span className={`flex items-center gap-1 font-semibold ${a.drift.drifting ? 'text-red-400' : 'text-emerald-400'}`}>
              <TrendingUp size={12} /> drift {a.drift.mismatch_pct}%
            </span>
          </Tip>
        )}
        {a.eval_pass_rate != null && (
          <Tip text={TIPS.evalPass}>
            <span className={`font-semibold ${a.eval_pass_rate >= 0.9 ? 'text-emerald-400' : 'text-orange-300'}`}>
              eval {fmtPct(a.eval_pass_rate)}
            </span>
          </Tip>
        )}
      </div>
      {a.agent_id === 'diagnosis-agent' && (
        <div className="mt-2 text-[10px] text-sky-400/90 flex items-center gap-1">
          <Eye size={11} /> The platform's own diagnosis agent — the observability platform is itself observed.
          <Tip text={TIPS.selfObserved} />
        </div>
      )}
    </button>
  )
}

function AgentDetail({ agentId, onBack }) {
  const [d, refetch] = usePoll(`/api/agents/${agentId}`, 2500)
  const [evalResult, setEvalResult] = useState(null)
  const [running, setRunning] = useState(false)
  if (!d) return null

  const runEvals = async () => {
    setRunning(true)
    try { setEvalResult(await post(`/api/agents/${agentId}/evals`)); refetch() }
    finally { setRunning(false) }
  }

  const daily = (d.daily || []).map((r) => ({
    ...r,
    success: +(r.success_rate * 100).toFixed(1),
    override: +(r.override_rate * 100).toFixed(1),
  }))
  const driftData = d.drift?.history?.map((h) => ({
    day: h.timestamp.slice(5, 10),
    'agent output': +(h.agent_output / 1e9).toFixed(2),
    'booked baseline': +(h.booked_baseline / 1e9).toFixed(2),
  }))
  const calib = (d.calibration?.bins || []).map((b) => ({ stated: b.stated, observed: b.observed, n: b.count }))

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <Btn kind="ghost" onClick={onBack}><ArrowLeft size={13} className="inline -mt-0.5" /> Fleet</Btn>
        <h2 className="text-base font-bold text-slate-100">{d.agent_name}</h2>
        <Badge className={HEALTH_BADGE[d.status === 'paused' ? 'paused' : 'healthy']}>{d.status.toUpperCase()}</Badge>
        <div className="ml-auto flex items-center gap-2">
          <Btn kind="primary" onClick={runEvals} disabled={running}>
            <FlaskConical size={13} className="inline -mt-0.5" /> {running ? 'Running…' : 'Run evals'}
          </Btn>
        </div>
      </div>
      <div className="text-xs text-slate-400 -mt-1">{d.description}</div>
      {evalResult && (
        <Card title={`Eval run — ${evalResult.cases} golden cases (SR 11-7 ongoing monitoring)`} help={TIPS.evalPass}
          right={<Badge className={evalResult.pass_rate >= 0.9 ? HEALTH_BADGE.healthy : HEALTH_BADGE.degraded}>
            PASS RATE {fmtPct(evalResult.pass_rate)}
          </Badge>}>
          <div className="max-h-36 overflow-y-auto text-[11px] space-y-0.5">
            {evalResult.results.map((r) => (
              <div key={r.case_id} className="flex gap-2">
                <span className={r.passed ? 'text-emerald-400' : 'text-red-400'}>{r.passed ? '✓' : '✗'}</span>
                <span className="mono text-slate-400">{r.case_id}</span>
                <span className="text-slate-500">{r.reason}</span>
              </div>
            ))}
          </div>
        </Card>
      )}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
        {driftData && driftData.length > 0 && (
          <Card title="Output drift — agent-computed RWA vs risk system of record (bn)" help={TIPS.drift}>
            <ResponsiveContainer width="100%" height={190}>
              <LineChart data={driftData}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                <XAxis dataKey="day" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} domain={['auto', 'auto']} />
                <Tooltip {...chartTip} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="agent output" stroke="#f97316" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="booked baseline" stroke="#38bdf8" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </Card>
        )}
        <Card title="Confidence calibration — stated vs observed success" help={TIPS.calibration}
          right={d.calibration?.overconfident
            && <Badge className={HEALTH_BADGE.degraded}>OVERCONFIDENT</Badge>}>
          {calib.length ? (
            <ResponsiveContainer width="100%" height={190}>
              <ScatterChart margin={{ top: 8, right: 8, bottom: 4, left: -18 }}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                <XAxis type="number" dataKey="stated" domain={[0.4, 1]} stroke="#64748b" fontSize={11}
                  label={{ value: 'stated confidence', fill: '#64748b', fontSize: 10, dy: 12 }} />
                <YAxis type="number" dataKey="observed" domain={[0.4, 1]} stroke="#64748b" fontSize={11} />
                <ReferenceLine segment={[{ x: 0.4, y: 0.4 }, { x: 1, y: 1 }]} stroke="#334155" strokeDasharray="4 4" />
                <Tooltip {...chartTip} />
                <Scatter data={calib} fill="#38bdf8" />
              </ScatterChart>
            </ResponsiveContainer>
          ) : <Empty>Not enough confidence-tagged runs yet.</Empty>}
        </Card>
        <Card title="Daily metrics — success % / override %" help={TIPS.overrideRate}>
          {daily.length ? (
            <ResponsiveContainer width="100%" height={180}>
              <LineChart data={daily}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                <XAxis dataKey="day" stroke="#64748b" fontSize={10} tickFormatter={(v) => v.slice(5)} />
                <YAxis stroke="#64748b" fontSize={11} domain={[0, 100]} />
                <Tooltip {...chartTip} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="success" stroke="#34d399" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="override" stroke="#fb923c" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          ) : <Empty>No runs yet.</Empty>}
        </Card>
        <Card title="Upstream data dependencies & guardrail events" help={TIPS.upstreamDeps}>
          <div className="text-[11px] text-slate-400 mb-1">Consumes (lineage — links agent runs to data breaks):</div>
          <div className="flex flex-wrap gap-1.5 mb-3">
            {(d.upstream_data_refs || []).map((r) => (
              <Badge key={r} className="text-sky-300 border-sky-900 bg-sky-950/50 mono">{r}</Badge>
            ))}
          </div>
          <div className="flex items-center gap-1 text-[11px] text-slate-400 mb-1">Guardrail events: <Tip text={TIPS.guardrails} /></div>
          <div className="max-h-32 overflow-y-auto space-y-1">
            {d.guardrail_events?.length ? d.guardrail_events.map((g, i) => (
              <div key={i} className="text-[11px] flex gap-2">
                <span className="mono text-slate-500">{g.timestamp?.slice(5, 16)}</span>
                <Badge className="text-red-300 border-red-900 bg-red-950/50">{g.type}</Badge>
                <span className="text-slate-500">{g.detail}</span>
              </div>
            )) : <Empty>None recorded.</Empty>}
          </div>
        </Card>
      </div>
      <Card title="Recent runs (telemetry via RiskLens SDK)">
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead><tr className="text-slate-500 text-left">
              {['time', 'task', 'model', 'outcome', 'override', 'confidence', 'latency', 'tokens', 'cost', 'output metric'].map((h) => {
                const tips = { confidence: TIPS.confidence, override: TIPS.overrideRate,
                               cost: TIPS.costToday, 'output metric': TIPS.outputMetric }
                return (
                  <th key={h} className="py-1 pr-3 font-medium">
                    {tips[h] ? <Tip text={tips[h]}><span className="border-b border-dotted border-slate-700">{h}</span></Tip> : h}
                  </th>)
              })}
            </tr></thead>
            <tbody>
              {(d.recent_runs || []).map((r) => (
                <tr key={r.event_id} className="border-t border-slate-800/60">
                  <td className="py-1 pr-3 mono text-slate-400">{r.timestamp?.slice(5, 16)}</td>
                  <td className="py-1 pr-3">{r.task_type}</td>
                  <td className="py-1 pr-3 text-slate-500">{r.model}</td>
                  <td className={`py-1 pr-3 font-semibold ${
                    r.outcome === 'success' ? 'text-emerald-400'
                      : r.outcome === 'failure' ? 'text-red-400' : 'text-orange-300'}`}>{r.outcome}</td>
                  <td className="py-1 pr-3">{r.human_override ? '⟲ human' : ''}</td>
                  <td className="py-1 pr-3 mono">{r.confidence ?? '–'}</td>
                  <td className="py-1 pr-3 mono">{r.latency_ms}ms</td>
                  <td className="py-1 pr-3 mono">{(r.input_tokens || 0) + (r.output_tokens || 0)}</td>
                  <td className="py-1 pr-3 mono">${(r.cost_estimate || 0).toFixed(4)}</td>
                  <td className="py-1 pr-3 mono text-slate-400">{r.output_metric ? fmtMoney(r.output_metric) : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}

export default function AgentsView({ params = [] }) {
  const [fleet] = usePoll('/api/agents', 2500)
  if (params[0]) return <AgentDetail agentId={params[0]} onBack={() => navigate('agents')} />
  return (
    <div className="space-y-3">
      <h2 className="text-sm font-semibold text-slate-300">
        AI Agent Fleet <span className="text-slate-500 font-normal">
          — every agent in the domain publishes telemetry into RiskLens via one SDK decorator</span>
      </h2>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {(fleet || []).map((a) => <FleetTile key={a.agent_id} a={a} onOpen={(id) => navigate('agents', id)} />)}
      </div>
    </div>
  )
}
