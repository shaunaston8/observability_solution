import { useState } from 'react'
import { Cable, CheckCircle2, Database, FileDown, Globe, Plus } from 'lucide-react'
import { post, usePoll } from '../api'
import { Badge, Btn, Card, Empty, Tip } from '../components/ui'
import { TIPS } from '../tooltips'

const TYPE_ICON = { file_drop: FileDown, database: Database, rest_api: Globe }
const HEALTH = {
  healthy: 'text-emerald-300 border-emerald-900 bg-emerald-950/50',
  degraded: 'text-orange-300 border-orange-900 bg-orange-950/50',
  failed: 'text-red-300 border-red-900 bg-red-950/50',
  pending: 'text-slate-400 border-slate-700 bg-slate-800/60',
}

function Wizard({ onDone }) {
  const [step, setStep] = useState(1)
  const [ctype, setCtype] = useState('file_drop')
  const [filePath, setFilePath] = useState('data/holdback/limits_covenants.csv')
  const [dataset, setDataset] = useState('limits_covenants')
  const [domain, setDomain] = useState('Limits & Covenants')
  const [inferred, setInferred] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)

  const infer = async () => {
    setBusy(true)
    try { setInferred(await post('/api/connectors/infer-schema', { file_path: filePath })); setStep(2) }
    catch (e) { alert(e.message) } finally { setBusy(false) }
  }
  const provision = async () => {
    setBusy(true)
    try {
      setResult(await post('/api/connectors/onboard', { dataset, domain, file_path: filePath }))
      setStep(3); onDone()
    } catch (e) { alert(e.message) } finally { setBusy(false) }
  }

  return (
    <Card title={`Add dataset — step ${step} of 3`}>
      {step === 1 && (
        <div className="space-y-3 text-xs">
          <div>
            <div className="text-slate-400 mb-1">1 · Pick connector type</div>
            <div className="flex gap-2">
              {['file_drop', 'rest_api', 'database'].map((t) => {
                const Icon = TYPE_ICON[t]
                return (
                  <button key={t} onClick={() => setCtype(t)}
                    className={`flex items-center gap-2 px-3 py-2 rounded-lg border ${
                      ctype === t ? 'border-sky-700 bg-sky-950/50 text-sky-300' : 'border-slate-700 bg-slate-800/60 text-slate-400'}`}>
                    <Icon size={14} /> {t}
                  </button>
                )
              })}
            </div>
          </div>
          <div>
            <div className="text-slate-400 mb-1">2 · Point at the source</div>
            <input value={filePath} onChange={(e) => setFilePath(e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 mono" />
            <div className="text-slate-600 mt-1">The limits &amp; covenants extract was held back from the initial load — onboard it live.</div>
          </div>
          <div className="flex gap-3">
            <label className="flex-1">
              <div className="text-slate-400 mb-1">Dataset name</div>
              <input value={dataset} onChange={(e) => setDataset(e.target.value)}
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 mono" />
            </label>
            <label className="flex-1">
              <div className="text-slate-400 mb-1">Map to domain</div>
              <select value={domain} onChange={(e) => setDomain(e.target.value)}
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2">
                {['Limits & Covenants', 'Credit Exposures', 'Ratings', 'Collateral', 'Finance Reconciliation'].map((d) => (
                  <option key={d}>{d}</option>))}
              </select>
            </label>
          </div>
          <Btn kind="primary" onClick={infer} disabled={busy}>{busy ? 'Inferring…' : 'Infer schema →'}</Btn>
        </div>
      )}
      {step === 2 && inferred && (
        <div className="space-y-3 text-xs">
          <div className="text-slate-400">
            Inferred from <span className="mono text-slate-300">{inferred.file}</span> — {inferred.row_count.toLocaleString()} rows.
            Proposed primary key: <span className="mono text-sky-300">{inferred.proposed_primary_key.join(', ') || 'none'}</span>
          </div>
          <table className="w-full">
            <thead><tr className="text-slate-500 text-left">
              {['column', 'inferred type', 'null rate', 'distinct ratio', 'candidate key', 'candidate FK'].map((h) => (
                <th key={h} className="py-1 pr-3 font-medium">{h}</th>))}
            </tr></thead>
            <tbody>
              {inferred.columns.map((c) => (
                <tr key={c.name} className="border-t border-slate-800/60">
                  <td className="py-1 pr-3 mono text-slate-200">{c.name}</td>
                  <td className="py-1 pr-3"><Badge className="text-sky-300 border-sky-900 bg-sky-950/40">{c.type}</Badge></td>
                  <td className="py-1 pr-3 mono">{(c.null_rate * 100).toFixed(1)}%</td>
                  <td className="py-1 pr-3 mono">{(c.distinct_ratio * 100).toFixed(0)}%</td>
                  <td className="py-1 pr-3">{c.candidate_key ? '✓' : ''}</td>
                  <td className="py-1 pr-3 mono text-emerald-300">{c.candidate_fk || ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="border border-sky-950 bg-sky-950/30 rounded-lg p-3 text-slate-300">
            On provision, RiskLens will auto-provision baseline health checks — <b>completeness</b>,
            <b> freshness</b>, <b>uniqueness</b> — and register a proposed <b>data contract v1</b>
            (schema, types, nullability, keys, T+1 09:00 freshness). Zero manual rule-writing.
          </div>
          <div className="flex gap-2">
            <Btn onClick={() => setStep(1)}>← Back</Btn>
            <Btn kind="success" onClick={provision} disabled={busy}>
              {busy ? 'Provisioning…' : 'Provision monitoring + contract'}
            </Btn>
          </div>
        </div>
      )}
      {step === 3 && result && (
        <div className="space-y-2 text-xs">
          <div className="flex items-center gap-2 text-emerald-300 font-semibold text-sm">
            <CheckCircle2 size={16} /> {result.dataset} onboarded — monitoring live
          </div>
          <div className="text-slate-400">
            Connector <span className="mono text-slate-200">{result.connector_id}</span> registered ·{' '}
            {result.rows_ingested.toLocaleString()} rows ingested · contract{' '}
            <span className="mono text-slate-200">{result.contract.dataset} v{result.contract.version}</span> registered ·{' '}
            checks provisioned: <span className="mono text-sky-300">{result.checks.join(', ')}</span>
          </div>
        </div>
      )}
    </Card>
  )
}

export default function ConnectorsView() {
  const [data, refetch] = usePoll('/api/connectors', 3000)
  const [contracts] = usePoll('/api/contracts', 5000)
  const [showWizard, setShowWizard] = useState(false)

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <h2 className="flex items-center gap-1.5 text-sm font-semibold text-slate-300">Connector registry
          <span className="text-slate-500 font-normal"> — all data enters through the pluggable framework; nothing is hardwired</span>
          <Tip text={TIPS.connectorRegistry} /></h2>
        <Btn kind="primary" className="ml-auto" onClick={() => setShowWizard(!showWizard)}>
          <Plus size={13} className="inline -mt-0.5" /> Add dataset
        </Btn>
      </div>
      {showWizard && <Wizard onDone={refetch} />}
      <Card>
        <table className="w-full text-xs">
          <thead><tr className="text-slate-500 text-left">
            {['connector', 'type', 'source', 'domain', 'target table', 'schedule', 'last sync', 'health'].map((h) => (
              <th key={h} className="py-1.5 pr-3 font-medium">
                {h === 'health'
                  ? <Tip text={TIPS.syncHealth}><span className="border-b border-dotted border-slate-700">{h}</span></Tip>
                  : h}
              </th>))}
          </tr></thead>
          <tbody>
            {(data?.connectors || []).map((c) => {
              const Icon = TYPE_ICON[c.type] || Cable
              return (
                <tr key={c.connector_id} className="border-t border-slate-800/60">
                  <td className="py-1.5 pr-3 text-slate-200">{c.name}</td>
                  <td className="py-1.5 pr-3"><span className="flex items-center gap-1.5 text-slate-400"><Icon size={13} />{c.type}</span></td>
                  <td className="py-1.5 pr-3 mono text-slate-500 max-w-56 truncate" title={c.source}>{c.source}</td>
                  <td className="py-1.5 pr-3">{c.target_domain}</td>
                  <td className="py-1.5 pr-3 mono text-slate-400">{c.target_table}</td>
                  <td className="py-1.5 pr-3 text-slate-500">{c.schedule}</td>
                  <td className="py-1.5 pr-3 mono text-slate-500">{c.last_sync?.slice(5, 16) || '—'}</td>
                  <td className="py-1.5 pr-3"><Badge className={HEALTH[c.sync_health] || HEALTH.pending}>{c.sync_health}</Badge></td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {data?.staged_batches?.length > 0 && (
          <div className="mt-3 pt-2 border-t border-slate-800 text-[11px]">
            <div className="flex items-center gap-1.5 text-slate-400 font-semibold mb-1">Staged batches (held from ingest) <Tip text={TIPS.stagedBatches} /></div>
            {data.staged_batches.map((s) => (
              <div key={s.id} className="flex gap-2 text-slate-500">
                <span className="mono text-slate-300">{s.batch_ref}</span>
                <Badge className={s.reason === 'contract_violation' ? HEALTH.degraded : HEALTH.pending}>{s.reason}</Badge>
              </div>
            ))}
          </div>
        )}
      </Card>
      <Card title="Data contracts / schema registry" help={TIPS.contracts}>
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2">
          {(contracts || []).map((c) => (
            <div key={`${c.dataset}-${c.version}`} className="border border-slate-800 rounded-lg p-2.5 text-[11px]">
              <div className="flex items-center gap-2">
                <span className="mono font-semibold text-slate-200">{c.dataset}</span>
                <Badge className="text-sky-300 border-sky-900 bg-sky-950/40">v{c.version}</Badge>
                <span className="ml-auto text-slate-500">{c.domain}</span>
              </div>
              <div className="text-slate-500 mt-1">
                {c.columns.length} columns · PK {c.primary_key.join('+') || '—'} · freshness {c.freshness_expectation}
              </div>
            </div>
          ))}
          {!contracts?.length && <Empty>No contracts registered.</Empty>}
        </div>
      </Card>
    </div>
  )
}
