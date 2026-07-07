import { useEffect, useState } from 'react'
import { FlaskConical, Plus, Trash2 } from 'lucide-react'
import { api, del, post, put, SEV_COLOR, usePoll } from '../api'
import { Badge, Btn, Card, Empty, Tip } from '../components/ui'
import { TIPS } from '../tooltips'

const CATEGORY_COLOR = {
  accuracy: 'text-orange-300 border-orange-950 bg-orange-950/40',
  completeness: 'text-sky-300 border-sky-900 bg-sky-950/40',
  timeliness: 'text-emerald-300 border-emerald-900 bg-emerald-950/40',
}

const PARAM_HINTS = {
  range_check: 'flags rows where the column falls outside [min, max]',
  null_rate: 'flags the dataset when the column’s null/blank share exceeds the cap',
  uniqueness: 'flags duplicate values of the key column(s)',
  freshness: 'flags the dataset when its latest load is older than the cap',
}

const inputCls = 'bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1.5 text-slate-200'

function RuleBuilder({ meta, onSaved }) {
  const [form, setForm] = useState({
    name: '', dataset: '', category: 'accuracy', check_type: 'range_check',
    severity: 'medium', params: {},
  })
  const [test, setTest] = useState(null)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)

  const datasets = Object.keys(meta.datasets || {})
  const columns = meta.datasets?.[form.dataset] || []
  const checkTypes = meta.categories?.[form.category] || []
  const set = (patch) => { setForm((f) => ({ ...f, ...patch })); setTest(null); setErr(null) }
  const setParam = (k, v) => set({ params: { ...form.params, [k]: v } })

  const payload = { ...form }

  const runTest = async () => {
    setBusy(true); setErr(null)
    try { setTest(await post('/api/rules/test', payload)) }
    catch (e) { setErr(e.message); setTest(null) }
    finally { setBusy(false) }
  }
  const save = async () => {
    setBusy(true); setErr(null)
    try { await post('/api/rules', payload); onSaved() }
    catch (e) { setErr(e.message) }
    finally { setBusy(false) }
  }

  return (
    <Card title="New rule — compose from governed templates, validated against live schema" help={TIPS.userRules}>
      <div className="flex flex-wrap items-end gap-3 text-xs">
        <label>
          <div className="text-slate-400 mb-1">Rule name</div>
          <input className={`${inputCls} w-56`} value={form.name} placeholder="e.g. LGD within policy range"
            onChange={(e) => set({ name: e.target.value })} />
        </label>
        <label>
          <div className="text-slate-400 mb-1">Dataset</div>
          <select className={inputCls} value={form.dataset}
            onChange={(e) => set({ dataset: e.target.value, params: {} })}>
            <option value="">choose…</option>
            {datasets.map((d) => <option key={d}>{d}</option>)}
          </select>
        </label>
        <label>
          <div className="flex items-center gap-1 text-slate-400 mb-1">Category <Tip text={TIPS.ruleCategory} /></div>
          <select className={inputCls} value={form.category}
            onChange={(e) => set({ category: e.target.value,
              check_type: meta.categories[e.target.value][0], params: {} })}>
            {Object.keys(meta.categories || {}).map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        <label>
          <div className="text-slate-400 mb-1">Check template</div>
          <select className={inputCls} value={form.check_type}
            onChange={(e) => set({ check_type: e.target.value, params: {} })}>
            {checkTypes.map((t) => <option key={t}>{t}</option>)}
          </select>
        </label>
        <label>
          <div className="text-slate-400 mb-1">Severity</div>
          <select className={inputCls} value={form.severity}
            onChange={(e) => set({ severity: e.target.value })}>
            {(meta.severities || []).map((s) => <option key={s}>{s}</option>)}
          </select>
        </label>
      </div>

      <div className="mt-3 flex flex-wrap items-end gap-3 text-xs">
        {['range_check', 'null_rate'].includes(form.check_type) && (
          <label>
            <div className="text-slate-400 mb-1">Column</div>
            <select className={inputCls} value={form.params.column || ''}
              onChange={(e) => setParam('column', e.target.value)}>
              <option value="">choose…</option>
              {columns.map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
        )}
        {form.check_type === 'range_check' && (
          <>
            <label><div className="text-slate-400 mb-1">Min (optional)</div>
              <input className={`${inputCls} w-28`} value={form.params.min ?? ''}
                onChange={(e) => setParam('min', e.target.value)} /></label>
            <label><div className="text-slate-400 mb-1">Max (optional)</div>
              <input className={`${inputCls} w-28`} value={form.params.max ?? ''}
                onChange={(e) => setParam('max', e.target.value)} /></label>
          </>
        )}
        {form.check_type === 'null_rate' && (
          <label><div className="text-slate-400 mb-1">Max null rate (0–1)</div>
            <input className={`${inputCls} w-28`} value={form.params.max_null_rate ?? ''}
              placeholder="0.01" onChange={(e) => setParam('max_null_rate', e.target.value)} /></label>
        )}
        {form.check_type === 'uniqueness' && (
          <label><div className="text-slate-400 mb-1">Key column(s), comma-separated</div>
            <input className={`${inputCls} w-64`} value={form.params.key ?? ''}
              placeholder="exposure_id, snapshot_date" onChange={(e) => setParam('key', e.target.value)} /></label>
        )}
        {form.check_type === 'freshness' && (
          <label><div className="text-slate-400 mb-1">Max age (hours)</div>
            <input className={`${inputCls} w-28`} value={form.params.max_age_hours ?? ''}
              placeholder="36" onChange={(e) => setParam('max_age_hours', e.target.value)} /></label>
        )}
        <span className="text-[11px] text-slate-500 pb-1.5">{PARAM_HINTS[form.check_type]}</span>
      </div>

      <div className="mt-3 flex items-center gap-2">
        <Tip text={TIPS.dryRun}>
          <Btn onClick={runTest} disabled={busy || !form.dataset || !form.name}>
            <FlaskConical size={13} className="inline -mt-0.5" /> Test rule (dry run)
          </Btn>
        </Tip>
        <Btn kind="success" onClick={save} disabled={busy || !form.dataset || !form.name}>
          Save &amp; activate
        </Btn>
        {err && <span className="text-[11px] text-red-300">{err.replace(/^\d+: /, '').replace(/[{}"]|detail:/g, '')}</span>}
      </div>
      {test && (
        <div className={`mt-3 rounded-lg border p-3 text-xs ${
          test.breached ? 'border-orange-900 bg-orange-950/20' : 'border-emerald-900 bg-emerald-950/20'}`}>
          <div className={`font-semibold ${test.breached ? 'text-orange-300' : 'text-emerald-300'}`}>
            {test.breached ? `WOULD BREACH — ${test.summary}` : `PASSES — ${test.summary}`}
          </div>
          {test.sample?.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {test.sample.map((s, i) => (
                <span key={i} className="mono text-[10px] px-1.5 py-0.5 bg-slate-800/70 rounded border border-slate-800 text-slate-400">{s}</span>
              ))}
            </div>
          )}
          <div className="mt-1.5 text-[10px] text-slate-500">
            Dry run only — nothing saved, no exception raised.
          </div>
        </div>
      )}
    </Card>
  )
}

export default function RulesView() {
  const [data, refetch] = usePoll('/api/rules', 3000)
  const [meta, setMeta] = useState(null)
  const [showBuilder, setShowBuilder] = useState(false)
  useEffect(() => { api('/api/rules/meta').then(setMeta) }, [])
  if (!data) return null

  const countCell = (r) => (
    <td className={`py-1.5 pr-3 mono font-bold ${r.open_exceptions ? 'text-orange-300' : 'text-slate-500'}`}>
      {r.total_exceptions} / {r.open_exceptions} open
    </td>
  )

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <h2 className="flex items-center gap-1.5 text-sm font-semibold text-slate-300">Detection rules
          <span className="text-slate-500 font-normal"> — built-in, auto-provisioned, and rules your domain experts author from governed templates</span>
          <Tip text={TIPS.ruleBreachFlow} />
        </h2>
        <Btn kind="primary" className="ml-auto" onClick={() => setShowBuilder(!showBuilder)}>
          <Plus size={13} className="inline -mt-0.5" /> New rule
        </Btn>
      </div>

      {showBuilder && meta && (
        <RuleBuilder meta={meta} onSaved={() => { setShowBuilder(false); refetch() }} />
      )}

      <Card title={`User-defined rules (${data.user.length})`} help={TIPS.userRules}>
        {data.user.length === 0 && <Empty>No user rules yet — click "New rule" to author one from a template.</Empty>}
        {data.user.length > 0 && (
          <table className="w-full text-xs">
            <thead><tr className="text-slate-500 text-left">
              {['rule', 'dataset', 'category', 'template', 'parameters', 'severity', 'raised / open', 'enabled', ''].map((h) => (
                <th key={h} className="py-1 pr-3 font-medium">{h}</th>))}
            </tr></thead>
            <tbody>
              {data.user.map((r) => (
                <tr key={r.rule_id} className={`border-t border-slate-800/60 ${r.enabled ? '' : 'opacity-50'}`}>
                  <td className="py-1.5 pr-3 text-slate-200 font-medium">{r.name}</td>
                  <td className="py-1.5 pr-3 mono text-slate-400">{r.dataset}</td>
                  <td className="py-1.5 pr-3"><Badge className={CATEGORY_COLOR[r.category]}>{r.category}</Badge></td>
                  <td className="py-1.5 pr-3 mono text-slate-400">{r.check_type}</td>
                  <td className="py-1.5 pr-3 mono text-slate-500 max-w-56 truncate">{JSON.stringify(r.params)}</td>
                  <td className="py-1.5 pr-3"><Badge className={SEV_COLOR[r.severity]}>{r.severity}</Badge></td>
                  {countCell(r)}
                  <td className="py-1.5 pr-3">
                    <input type="checkbox" checked={!!r.enabled}
                      onChange={(e) => put(`/api/rules/${r.rule_id}`, { enabled: e.target.checked }).then(refetch)} />
                  </td>
                  <td className="py-1.5 pr-3">
                    <button className="text-slate-600 hover:text-red-400"
                      onClick={() => { if (confirm(`Delete rule "${r.name}"?`)) del(`/api/rules/${r.rule_id}`).then(refetch) }}>
                      <Trash2 size={13} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Card title={`Built-in detection rules (${data.builtin.length})`} help={TIPS.builtinRules}>
        <table className="w-full text-xs">
          <thead><tr className="text-slate-500 text-left">
            {['rule', 'break type', 'dataset', 'severity', 'raised / open', 'description'].map((h) => (
              <th key={h} className="py-1 pr-3 font-medium">{h}</th>))}
          </tr></thead>
          <tbody>
            {data.builtin.map((r) => (
              <tr key={r.rule_id} className="border-t border-slate-800/60">
                <td className="py-1.5 pr-3 mono text-slate-200">{r.rule_id}</td>
                <td className="py-1.5 pr-3 mono text-slate-500">{r.break_type}</td>
                <td className="py-1.5 pr-3 mono text-slate-400">{r.table}</td>
                <td className="py-1.5 pr-3"><Badge className={SEV_COLOR[r.severity]}>{r.severity}</Badge></td>
                {countCell(r)}
                <td className="py-1.5 pr-3 text-slate-500 max-w-md truncate" title={r.description}>{r.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card title={`Learned anomaly monitors (${(data.anomaly_monitors || []).length}) — no thresholds written by anyone`}
        help={TIPS.anomalyMonitors}>
        <table className="w-full text-xs">
          <thead><tr className="text-slate-500 text-left">
            {['dataset', 'metric', 'learned baseline (mean ± std)', 'latest observed', 'z-score', 'status'].map((h) => (
              <th key={h} className="py-1 pr-3 font-medium">{h}</th>))}
          </tr></thead>
          <tbody>
            {(data.anomaly_monitors || []).map((m) => (
              <tr key={`${m.dataset}|${m.metric}`} className="border-t border-slate-800/60">
                <td className="py-1.5 pr-3 mono text-slate-200">{m.dataset}</td>
                <td className="py-1.5 pr-3 mono text-slate-400">{m.metric}</td>
                <td className="py-1.5 pr-3 mono text-slate-500">
                  {m.latest ? `${m.latest.baseline_mean.toLocaleString()} ± ${m.latest.baseline_std.toLocaleString()}` : '—'}
                </td>
                <td className="py-1.5 pr-3 mono">{m.latest ? m.latest.observed.toLocaleString() : '—'}</td>
                <td className={`py-1.5 pr-3 mono font-bold ${
                  m.latest && Math.abs(m.latest.z_score) >= m.z_threshold ? 'text-red-400' : 'text-slate-400'}`}>
                  {m.latest ? `${m.latest.z_score > 0 ? '+' : ''}${m.latest.z_score}σ` : '—'}
                </td>
                <td className="py-1.5 pr-3">
                  <Badge className={m.learning ? 'text-slate-400 border-slate-700 bg-slate-800/60'
                    : Math.abs(m.latest.z_score) >= m.z_threshold
                      ? 'text-red-300 border-red-900 bg-red-950/50'
                      : 'text-emerald-300 border-emerald-900 bg-emerald-950/50'}>
                    {m.learning ? 'learning baseline' : Math.abs(m.latest.z_score) >= m.z_threshold ? 'ANOMALOUS' : 'within baseline'}
                  </Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {data.provisioned.length > 0 && (
        <Card title={`Auto-provisioned checks (${data.provisioned.length})`} help={TIPS.provisionedRules}>
          <table className="w-full text-xs">
            <thead><tr className="text-slate-500 text-left">
              {['dataset', 'check', 'parameters'].map((h) => (
                <th key={h} className="py-1 pr-3 font-medium">{h}</th>))}
            </tr></thead>
            <tbody>
              {data.provisioned.map((p) => (
                <tr key={p.id} className="border-t border-slate-800/60">
                  <td className="py-1.5 pr-3 mono text-slate-200">{p.dataset}</td>
                  <td className="py-1.5 pr-3 mono text-slate-400">{p.check_type}</td>
                  <td className="py-1.5 pr-3 mono text-slate-500">{JSON.stringify(p.params)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
