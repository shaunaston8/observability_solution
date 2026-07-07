import { useState } from 'react'
import { Info } from 'lucide-react'

/**
 * Hover tooltip. Renders its children (or an ⓘ icon when none) and shows the
 * text in a fixed-position bubble on hover — fixed positioning escapes
 * overflow/scroll containers, and it flips above the anchor near the bottom
 * of the viewport.
 */
export function Tip({ text, children, className = '' }) {
  const [pos, setPos] = useState(null)
  if (!text) return children ?? null
  const show = (e) => {
    const r = e.currentTarget.getBoundingClientRect()
    const flip = r.bottom > window.innerHeight - 140
    setPos({
      x: Math.min(Math.max(r.left + r.width / 2, 140), window.innerWidth - 140),
      y: flip ? r.top - 6 : r.bottom + 6,
      flip,
    })
  }
  return (
    <span className={`inline-flex items-center cursor-help ${className}`}
      onMouseEnter={show} onMouseLeave={() => setPos(null)}>
      {children ?? <Info size={12} className="text-slate-500 hover:text-sky-300 shrink-0" />}
      {pos && (
        <span
          style={{
            position: 'fixed', left: pos.x, top: pos.y, zIndex: 60,
            transform: pos.flip ? 'translate(-50%, -100%)' : 'translateX(-50%)',
          }}
          className="w-64 rounded-lg border border-slate-600 bg-slate-800/95 px-3 py-2
            text-[11px] font-normal normal-case tracking-normal text-slate-200
            leading-relaxed shadow-2xl pointer-events-none text-left whitespace-normal">
          {text}
        </span>
      )}
    </span>
  )
}

export function Card({ title, right, help, children, className = '' }) {
  return (
    <div className={`bg-slate-900/70 border border-slate-800 rounded-xl ${className}`}>
      {(title || right) && (
        <div className="flex items-center justify-between px-4 pt-3 pb-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">
            <span>{title}</span>
            {help && <Tip text={help} />}
          </div>
          {right}
        </div>
      )}
      <div className="px-4 pb-4">{children}</div>
    </div>
  )
}

export function Badge({ children, className = '' }) {
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold ${className}`}>
      {children}
    </span>
  )
}

export function Stat({ label, value, sub, accent = 'text-slate-100', help }) {
  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl px-4 py-3 min-w-[130px]">
      <div className={`text-2xl font-bold mono ${accent}`}>{value}</div>
      <div className="flex items-center gap-1 text-[11px] uppercase tracking-[0.1em] text-slate-400 mt-0.5">
        <span>{label}</span>
        {help && <Tip text={help} />}
      </div>
      {sub && <div className="text-[11px] text-slate-500 mt-0.5">{sub}</div>}
    </div>
  )
}

export function Empty({ children }) {
  return <div className="text-sm text-slate-500 py-6 text-center">{children}</div>
}

export function Btn({ children, onClick, kind = 'default', disabled, className = '', title }) {
  const kinds = {
    default: 'bg-slate-800 hover:bg-slate-700 text-slate-200 border-slate-700',
    primary: 'bg-sky-700 hover:bg-sky-600 text-white border-sky-600',
    success: 'bg-emerald-700 hover:bg-emerald-600 text-white border-emerald-600',
    danger: 'bg-red-900 hover:bg-red-800 text-red-100 border-red-800',
    ghost: 'bg-transparent hover:bg-slate-800 text-slate-300 border-transparent',
  }
  return (
    <button title={title} disabled={disabled} onClick={onClick}
      className={`px-3 py-1.5 rounded-lg border text-xs font-semibold transition-colors
        disabled:opacity-40 disabled:cursor-not-allowed ${kinds[kind]} ${className}`}>
      {children}
    </button>
  )
}

export function StatusDot({ status }) {
  const c = { green: 'bg-emerald-400', amber: 'bg-amber-400', red: 'bg-red-500' }[status] || 'bg-slate-500'
  return <span className={`inline-block w-2 h-2 rounded-full ${c}`} />
}
