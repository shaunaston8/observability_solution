import {
  Activity, BookOpen, Bot, Cable, FileBarChart2, ListChecks, ShieldCheck, SlidersHorizontal, Workflow,
} from 'lucide-react'
import ReplayBar from './components/ReplayBar'
import ActivityTicker from './components/ActivityTicker'
import HealthView from './views/HealthView'
import AgentsView from './views/AgentsView'
import ExceptionsView from './views/ExceptionsView'
import RulesView from './views/RulesView'
import ActionsPanel from './views/ActionsPanel'
import RemediationLogView from './views/RemediationLogView'
import ConnectorsView from './views/ConnectorsView'
import ReportsView from './views/ReportsView'
import { usePoll } from './api'
import { navigate, useHashRoute } from './router'

// Sidebar grouped by how the platform is used: watch it, work the queue,
// shape the controls, take it to the board.
const NAV_SECTIONS = [
  {
    section: 'Monitor',
    items: [
      { id: 'health', label: 'Live Data Health', icon: Activity, view: HealthView },
      { id: 'agents', label: 'AI Agent Fleet', icon: Bot, view: AgentsView },
    ],
  },
  {
    section: 'Respond',
    items: [
      { id: 'exceptions', label: 'Exceptions Feed', icon: ListChecks, view: ExceptionsView },
      { id: 'actions', label: 'Agentic Actions', icon: Workflow, view: ActionsPanel },
      { id: 'log', label: 'Remediation Log', icon: ShieldCheck, view: RemediationLogView },
    ],
  },
  {
    section: 'Configure',
    items: [
      { id: 'rules', label: 'Detection Rules', icon: SlidersHorizontal, view: RulesView },
      { id: 'connectors', label: 'Connectors', icon: Cable, view: ConnectorsView },
    ],
  },
  {
    section: 'Report',
    items: [
      { id: 'reports', label: 'Reports & Views', icon: FileBarChart2, view: ReportsView },
    ],
  },
]
const ALL_ITEMS = NAV_SECTIONS.flatMap((s) => s.items)

export default function App() {
  const route = useHashRoute()
  const active = ALL_ITEMS.find((n) => n.id === route[0]) || ALL_ITEMS[0]
  const params = route.slice(1)
  const [exceptions] = usePoll('/api/exceptions?open_only=true', 2500)
  const [chain] = usePoll('/api/remediation-log/verify', 5000)
  const openCount = exceptions?.length ?? 0
  const awaiting = exceptions?.filter((e) => e.state === 'AWAITING_APPROVAL').length ?? 0
  const View = active.view

  return (
    <div className="h-screen flex flex-col">
      <header className="flex items-center gap-4 px-4 py-2.5 bg-slate-950 border-b border-slate-800">
        <div className="flex items-baseline gap-2">
          <span className="text-lg font-bold tracking-tight text-white">RiskLens</span>
          <span className="text-[11px] text-slate-400 uppercase tracking-[0.14em]">
            Credit Risk Data &amp; AI Observability
          </span>
        </div>
        <div className="ml-auto flex items-center gap-3 text-[11px] text-slate-400">
          <span>Observability → Detection → Diagnosis → Agentic Remediation</span>
          <a href="/guide/" target="_blank" rel="noreferrer"
            className="flex items-center gap-1 px-2 py-0.5 rounded-full border border-slate-700 bg-slate-900 hover:text-sky-300 hover:border-sky-800">
            <BookOpen size={11} /> User guide
          </a>
          <span className={`px-2 py-0.5 rounded-full border font-semibold ${
            chain?.valid ? 'text-emerald-400 border-emerald-900 bg-emerald-950/50'
              : 'text-red-400 border-red-900 bg-red-950/50'}`}>
            {chain ? (chain.valid ? 'CHAIN VERIFIED' : 'CHAIN BROKEN') : '…'}
          </span>
        </div>
      </header>
      <ReplayBar />
      <ActivityTicker />
      <div className="flex flex-1 overflow-hidden">
        <nav className="w-52 shrink-0 bg-slate-950 border-r border-slate-800 py-2 flex flex-col gap-0.5">
          {NAV_SECTIONS.map(({ section, items }) => (
            <div key={section}>
              <div className="px-4 pt-3 pb-1 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-600">
                {section}
              </div>
              {items.map(({ id, label, icon: Icon }) => (
                <button key={id} onClick={() => navigate(id)}
                  className={`w-[calc(100%-16px)] flex items-center gap-2.5 mx-2 px-3 py-2 rounded-lg text-[13px] font-medium text-left transition-colors ${
                    active.id === id ? 'bg-sky-950/70 text-sky-300 border border-sky-900'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900 border border-transparent'}`}>
                  <Icon size={15} />
                  <span className="flex-1">{label}</span>
                  {id === 'exceptions' && openCount > 0 && (
                    <span className="text-[10px] font-bold bg-orange-950 text-orange-300 border border-orange-900 rounded-full px-1.5">
                      {openCount}
                    </span>
                  )}
                  {id === 'actions' && awaiting > 0 && (
                    <span className="text-[10px] font-bold bg-red-950 text-red-300 border border-red-900 rounded-full px-1.5">
                      {awaiting}
                    </span>
                  )}
                </button>
              ))}
            </div>
          ))}
          <div className="mt-auto px-4 pb-2 text-[10px] text-slate-600 leading-relaxed">
            Synthetic data only (seed 42).<br />
            SR 11-7 challenge &amp; approval applies to all High / Critical remediations.
          </div>
        </nav>
        <main className="flex-1 overflow-y-auto p-4">
          <View params={params} />
        </main>
      </div>
    </div>
  )
}
