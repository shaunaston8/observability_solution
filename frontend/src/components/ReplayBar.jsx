import { Pause, Play, RotateCcw, SkipForward, Zap } from 'lucide-react'
import { post, usePoll } from '../api'
import { TIPS } from '../tooltips'
import { Btn, Tip } from './ui'

/** Injected-break markers on the timeline: presenters can see where each
 * break lands and what "Next event" is heading towards. */
function TimelineMarkers({ manifest, state }) {
  if (!manifest?.breaks) return null
  const t0 = new Date(state.sim_start), t1 = new Date(state.sim_end)
  const frac = (t) => Math.min(Math.max((new Date(t) - t0) / (t1 - t0), 0), 1)
  return manifest.breaks.map((b) => {
    const landed = b.loaded_at <= state.sim_time
    const golden = b.break_id === 'BRK-03'
    return (
      <span key={b.break_id} className="absolute -top-[3px]" style={{ left: `${frac(b.loaded_at) * 100}%` }}>
        <Tip text={`${b.loaded_at.slice(5, 16)} · ${b.break_type} — ${b.description}`}>
          <span className={`block w-2.5 h-2.5 rounded-full border-2 border-slate-900 -translate-x-1/2 ${
            golden ? (landed ? 'bg-red-400' : 'bg-red-900')
              : (landed ? 'bg-amber-400' : 'bg-slate-600')}`} />
        </Tip>
      </span>
    )
  })
}

export default function ReplayBar() {
  const [state, refetch] = usePoll('/api/replay/state', 1000)
  const [manifest] = usePoll('/api/manifest', 3600000)
  if (!state) return <div className="h-12" />
  const act = (p, body) => post(p, body).then(refetch)
  const day = state.sim_time?.slice(0, 10)
  const time = state.sim_time?.slice(11, 16)
  const progress = state.sim_time && state.sim_start && state.sim_end
    ? (new Date(state.sim_time) - new Date(state.sim_start)) /
      (new Date(state.sim_end) - new Date(state.sim_start)) : 0

  return (
    <div className="flex items-center gap-3 px-4 py-2 bg-slate-900 border-b border-slate-800">
      <div className="flex items-center gap-2">
        <span className={`w-2 h-2 rounded-full ${state.playing ? 'bg-emerald-400 pulse-dot' : 'bg-slate-500'}`} />
        <Tip text={TIPS.replay}>
          <span className="text-[11px] uppercase tracking-[0.12em] text-slate-400 font-semibold border-b border-dotted border-slate-700">
            Scenario replay
          </span>
        </Tip>
      </div>
      <div className="mono text-sm font-bold text-sky-300">{day}</div>
      <div className="mono text-sm text-slate-400">{time}</div>
      <div className="relative flex-1 h-1.5 bg-slate-800 rounded-full max-w-md">
        <div className="h-full bg-sky-500 rounded-full transition-all" style={{ width: `${Math.min(progress * 100, 100)}%` }} />
        <TimelineMarkers manifest={manifest} state={state} />
      </div>
      <div className="flex items-center gap-1.5">
        {state.playing
          ? <Btn onClick={() => act('/api/replay/pause')}><Pause size={13} className="inline -mt-0.5" /> Pause</Btn>
          : <Btn kind="primary" onClick={() => act('/api/replay/play')}><Play size={13} className="inline -mt-0.5" /> Play</Btn>}
        <Btn onClick={() => act('/api/replay/jump')} title="Jump to next event">
          <SkipForward size={13} className="inline -mt-0.5" /> Next event
        </Btn>
        <select
          className="bg-slate-800 border border-slate-700 rounded-lg text-xs px-2 py-1.5 text-slate-200"
          value={state.seconds_per_day}
          onChange={(e) => act('/api/replay/speed', { seconds_per_day: Number(e.target.value) })}>
          <option value={2}>2s / day</option>
          <option value={5}>5s / day</option>
          <option value={10}>10s / day</option>
          <option value={30}>30s / day</option>
        </select>
        <Btn onClick={() => act('/api/replay/instant')} title="Instant load: fast-forward the full timeline">
          <Zap size={13} className="inline -mt-0.5" /> Instant
        </Btn>
        <Btn kind="ghost" onClick={() => { if (confirm('Reset the replay timeline?')) act('/api/replay/reset') }}
          title="Reset timeline">
          <RotateCcw size={13} className="inline -mt-0.5" />
        </Btn>
      </div>
    </div>
  )
}
