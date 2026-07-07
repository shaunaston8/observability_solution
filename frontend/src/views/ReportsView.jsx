import { useEffect, useState } from 'react'
import { CalendarClock, FileBarChart2, FolderOpen } from 'lucide-react'
import { api, del, post, usePoll } from '../api'
import { Badge, Btn, Card, Empty } from '../components/ui'
import { TIPS } from '../tooltips'

export default function ReportsView() {
  const [archive, refetch] = usePoll('/api/reports', 3000)
  const [views, setViews] = useState([])
  const [busy, setBusy] = useState(false)
  const loadViews = () => api('/api/views').then(setViews)
  useEffect(() => { loadViews() }, [])

  const generate = async () => {
    setBusy(true)
    try {
      const r = await post('/api/reports/board-pack')
      refetch()
      window.open(`/api/reports/file/${r.filename}`, '_blank')
    } finally { setBusy(false) }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-semibold text-slate-300">Reports &amp; views</h2>
        <Btn kind="primary" className="ml-auto" onClick={generate} disabled={busy}>
          <FileBarChart2 size={13} className="inline -mt-0.5" /> {busy ? 'Generating…' : 'Generate board pack'}
        </Btn>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        <Card title="Reports archive — one-click packs + scheduled daily snapshots stamped during replay" help={TIPS.scheduledPacks}>
          <div className="space-y-1 max-h-96 overflow-y-auto">
            {(archive || []).map((r) => (
              <div key={r.id} className="flex items-center gap-2 text-xs py-1 border-b border-slate-800/50">
                {r.scheduled
                  ? <CalendarClock size={13} className="text-sky-400 shrink-0" />
                  : <FolderOpen size={13} className="text-emerald-400 shrink-0" />}
                <a className="mono text-sky-300 hover:underline truncate" target="_blank" rel="noreferrer"
                  href={`/api/reports/file/${r.filename}`}>{r.filename}</a>
                <Badge className={r.scheduled ? 'text-sky-300 border-sky-900 bg-sky-950/40'
                  : 'text-emerald-300 border-emerald-900 bg-emerald-950/40'}>
                  {r.scheduled ? 'scheduled' : 'on demand'}
                </Badge>
                <span className="ml-auto mono text-slate-500 shrink-0">sim {r.sim_time?.slice(5, 16)}</span>
              </div>
            ))}
            {!archive?.length && <Empty>No packs generated yet — click "Generate board pack" or let the replay schedule stamp them daily.</Empty>}
          </div>
        </Card>
        <Card title="Saved views (persisted per user, survive restarts)" help={TIPS.savedViews}>
          <div className="space-y-1.5">
            {views.map((v) => (
              <div key={v.id} className="flex items-center gap-2 text-xs py-1 border-b border-slate-800/50">
                <Badge className="text-slate-300 border-slate-700 bg-slate-800/60">{v.view}</Badge>
                <span className="font-semibold text-slate-200">{v.name}</span>
                <span className="mono text-slate-500 truncate">{JSON.stringify(v.config)}</span>
                <button className="ml-auto text-slate-600 hover:text-red-400"
                  onClick={() => del(`/api/views/${v.id}`).then(loadViews)}>delete</button>
              </div>
            ))}
            {!views.length && <Empty>No saved views yet — save one from the Exceptions Feed filters.</Empty>}
          </div>
        </Card>
      </div>
    </div>
  )
}
