import { useEffect, useRef, useState } from 'react'

export async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`${res.status}: ${text}`)
  }
  return res.json()
}

export const post = (path, body = {}) => api(path, { method: 'POST', body })
export const put = (path, body = {}) => api(path, { method: 'PUT', body })
export const del = (path) => api(path, { method: 'DELETE' })

/** Poll an endpoint on an interval; returns [data, refetchNow]. */
export function usePoll(path, intervalMs = 2000, deps = []) {
  const [data, setData] = useState(null)
  const alive = useRef(true)
  const fetchNow = async () => {
    try {
      const d = await api(path)
      if (alive.current) setData(d)
    } catch { /* backend may be mid-restart; keep last data */ }
  }
  useEffect(() => {
    alive.current = true
    fetchNow()
    const t = setInterval(fetchNow, intervalMs)
    return () => { alive.current = false; clearInterval(t) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, intervalMs, ...deps])
  return [data, fetchNow]
}

export const fmtNum = (x, digits = 0) =>
  x === null || x === undefined ? '–'
    : Number(x).toLocaleString('en-GB', { maximumFractionDigits: digits })

export const fmtMoney = (x) => {
  if (x === null || x === undefined) return '–'
  const v = Math.abs(x)
  if (v >= 1e9) return `${(x / 1e9).toFixed(1)}B`
  if (v >= 1e6) return `${(x / 1e6).toFixed(1)}M`
  if (v >= 1e3) return `${(x / 1e3).toFixed(0)}K`
  return `${x.toFixed(0)}`
}

export const fmtPct = (x, digits = 0) =>
  x === null || x === undefined ? '–' : `${(x * 100).toFixed(digits)}%`

/** Relative simulated-time label, e.g. "3h ago" (sim clock, not wall clock). */
export const relSim = (ts, simNow) => {
  if (!ts || !simNow) return ''
  const ms = new Date(simNow) - new Date(ts)
  if (ms < 60000) return 'just now'
  const h = ms / 3600000
  if (h < 1) return `${Math.round(ms / 60000)}m ago`
  if (h < 48) return `${Math.round(h)}h ago`
  return `${Math.round(h / 24)}d ago`
}

export const simDay = (simTime) => {
  if (!simTime) return ''
  const d = new Date(simTime)
  return d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
}

export const SEV_COLOR = {
  low: 'text-sky-400 bg-sky-950/60 border-sky-900',
  medium: 'text-amber-400 bg-amber-950/50 border-amber-900',
  high: 'text-orange-400 bg-orange-950/50 border-orange-900',
  critical: 'text-red-400 bg-red-950/60 border-red-900',
}

export const TIER_COLOR = {
  Low: 'text-emerald-400 bg-emerald-950/60 border-emerald-900',
  Medium: 'text-sky-400 bg-sky-950/60 border-sky-900',
  High: 'text-orange-400 bg-orange-950/50 border-orange-900',
  Critical: 'text-red-400 bg-red-950/60 border-red-900',
}

export const STATE_COLOR = {
  DETECTED: 'text-amber-300', TRIAGED: 'text-amber-300', DIAGNOSED: 'text-sky-300',
  ACTION_PROPOSED: 'text-sky-300', AWAITING_APPROVAL: 'text-orange-300',
  AUTO_APPROVED: 'text-emerald-300', EXECUTING: 'text-emerald-300',
  VERIFYING: 'text-emerald-300', RESOLVED: 'text-emerald-400',
  ROLLBACK: 'text-red-300', ESCALATED: 'text-red-400',
  REJECTED: 'text-slate-400', SUPPRESSED: 'text-slate-500',
}
