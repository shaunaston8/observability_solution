import { useState } from 'react'
import { Link2, ShieldCheck, ShieldX } from 'lucide-react'
import { api, usePoll } from '../api'
import { openException } from '../router'
import { Badge, Btn, Card, Tip } from '../components/ui'
import { TIPS } from '../tooltips'

const EVENT_COLOR = {
  exception_detected: 'text-amber-300', state_transition: 'text-slate-400',
  action_executed: 'text-emerald-300', verification_passed: 'text-emerald-400',
  verification_failed: 'text-red-400', rollback_executed: 'text-red-300',
  human_approval: 'text-sky-300', action_modified: 'text-sky-300',
}

export default function RemediationLogView() {
  const [data] = usePoll('/api/remediation-log?limit=400', 3000)
  const [verify, setVerify] = useState(null)
  if (!data) return null
  const chain = verify || data.chain

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <h2 className="text-sm font-semibold text-slate-300">Remediation log
          <span className="text-slate-500 font-normal"> — append-only, hash-chained: each row stores sha256(prev_hash + payload)</span>
        </h2>
        <div className="ml-auto flex items-center gap-2">
          <Tip text={TIPS.chain}>
            <Badge className={chain.valid ? 'text-emerald-300 border-emerald-900 bg-emerald-950/50'
              : 'text-red-300 border-red-900 bg-red-950/50'}>
              {chain.valid ? <><ShieldCheck size={12} /> CHAIN INTEGRITY VERIFIED · {chain.entries} ENTRIES</>
                : <><ShieldX size={12} /> CHAIN BROKEN AT SEQ {chain.broken_at_seq}</>}
            </Badge>
          </Tip>
          <Btn kind="primary" onClick={() => api('/api/remediation-log/verify').then(setVerify)}>
            Verify chain now
          </Btn>
        </div>
      </div>
      <Card>
        <div className="space-y-0.5 max-h-[calc(100vh-220px)] overflow-y-auto">
          {data.entries.map((e) => (
            <div key={e.seq} className="flex gap-2 items-baseline text-[11px] py-1 border-b border-slate-800/40">
              <span className="mono text-slate-600 w-10 shrink-0">#{e.seq}</span>
              <span className="mono text-slate-500 w-24 shrink-0">{e.ts?.slice(5, 16)}</span>
              <span className={`mono font-semibold w-40 shrink-0 ${EVENT_COLOR[e.event_type] || 'text-slate-300'}`}>
                {e.event_type}
              </span>
              <span className="mono w-32 shrink-0">
                {e.exception_id ? (
                  <button className="text-sky-400 hover:text-sky-200 hover:underline decoration-dotted"
                    onClick={() => openException(e.exception_id)}>
                    {e.exception_id}
                  </button>
                ) : ''}
              </span>
              <span className="text-slate-400 flex-1 min-w-0">
                {e.payload.from && <span className="mono">{e.payload.from} → {e.payload.to} · </span>}
                {e.payload.before && <span className="text-slate-500">before: {e.payload.before} · </span>}
                {e.payload.after && <span className="text-emerald-300/80">after: {e.payload.after}</span>}
                {!e.payload.before && (e.payload.reason || e.payload.title || '')}
                {e.payload.decision && <span className="text-sky-300"> decision: {e.payload.decision}</span>}
              </span>
              <span className="text-slate-500 w-24 shrink-0 text-right">{e.actor}</span>
              <span className="mono text-slate-700 w-20 shrink-0 flex items-center gap-1 justify-end" title={e.hash}>
                <Link2 size={10} />{e.hash?.slice(0, 8)}
              </span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}
