import { Radio } from 'lucide-react'
import { usePoll } from '../api'
import { openException } from '../router'

const SHOW = {
  exception_detected: { label: 'detected', cls: 'text-amber-300 border-amber-900/70' },
  action_executed: { label: 'executed', cls: 'text-emerald-300 border-emerald-900/70' },
  human_approval: { label: 'approved', cls: 'text-sky-300 border-sky-900/70' },
  verification_passed: { label: 'verified', cls: 'text-emerald-300 border-emerald-900/70' },
  verification_failed: { label: 'verify failed', cls: 'text-red-300 border-red-900/70' },
  rollback_executed: { label: 'rolled back', cls: 'text-red-300 border-red-900/70' },
  action_modified: { label: 'modified', cls: 'text-sky-300 border-sky-900/70' },
}

/** Live feed of the latest remediation-log events so changes happening on
 * other views stay visible. Click an entry to jump to the exception. */
export default function ActivityTicker() {
  const [data] = usePoll('/api/remediation-log?limit=25', 2000)
  const events = (data?.entries || [])
    .filter((e) => SHOW[e.event_type] && e.exception_id)
    .slice(0, 3)
  if (!events.length) return null
  return (
    <div className="flex items-center gap-2 px-4 py-1 bg-slate-950 border-b border-slate-800/70 overflow-hidden">
      <span className="flex items-center gap-1 text-[10px] uppercase tracking-[0.12em] text-slate-500 shrink-0">
        <Radio size={11} className="text-sky-500" /> Activity
      </span>
      {events.map((e) => {
        const s = SHOW[e.event_type]
        const what = e.payload?.action_id || e.payload?.break_type || ''
        return (
          <button key={e.seq} onClick={() => openException(e.exception_id)}
            className={`flex items-center gap-1.5 px-2 py-0.5 rounded-full border bg-slate-900/80
              text-[10px] hover:border-sky-700 transition-colors shrink-0 ${s.cls}`}
            title={`${e.ts} · ${e.event_type} · ${e.exception_id}`}>
            <span className="mono text-slate-500">{e.ts?.slice(11, 16)}</span>
            <span className="font-semibold">{s.label}</span>
            {what && <span className="mono text-slate-400 max-w-44 truncate">{what}</span>}
            <span className="mono text-slate-500">{e.exception_id}</span>
          </button>
        )
      })}
    </div>
  )
}
