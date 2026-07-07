/** Interactive-ish lineage DAG: nodes laid out in columns by type
 * (source → tables → report → agents), curved SVG edges, status colouring,
 * and a blast-radius caption. Data shape comes from /api/exceptions/{id}
 * (built by backend/app/lineage.py). */

const COLUMN_ORDER = ['source', 'table', 'report', 'agent']
const COLUMN_LABEL = { source: 'source system', table: 'datasets', report: 'report', agent: 'AI agents' }

const STATUS_STYLE = {
  broken: { fill: '#450a0a', stroke: '#ef4444', text: '#fca5a5' },
  impacted: { fill: '#431407', stroke: '#f97316', text: '#fdba74' },
  ok: { fill: '#0f172a', stroke: '#475569', text: '#cbd5e1' },
}

const NODE_W = 168
const NODE_H = 40
const COL_GAP = 70
const ROW_GAP = 16
const PAD = 12

export default function LineageGraph({ graph }) {
  if (!graph?.nodes?.length) return null
  const columns = COLUMN_ORDER
    .map((type) => ({ type, nodes: graph.nodes.filter((n) => n.type === type) }))
    .filter((c) => c.nodes.length > 0)

  const maxRows = Math.max(...columns.map((c) => c.nodes.length))
  const height = PAD * 2 + 18 + maxRows * (NODE_H + ROW_GAP) - ROW_GAP
  const width = PAD * 2 + columns.length * NODE_W + (columns.length - 1) * COL_GAP

  // node id -> {x, y} centre-left/right anchors
  const pos = {}
  columns.forEach((col, ci) => {
    const colHeight = col.nodes.length * (NODE_H + ROW_GAP) - ROW_GAP
    const yStart = PAD + 18 + (height - PAD * 2 - 18 - colHeight) / 2
    col.nodes.forEach((n, ri) => {
      pos[n.id] = {
        x: PAD + ci * (NODE_W + COL_GAP),
        y: yStart + ri * (NODE_H + ROW_GAP),
      }
    })
  })

  const br = graph.blast_radius || {}
  return (
    <div className="overflow-x-auto">
      <svg width={width} height={height} className="min-w-full">
        {columns.map((col, ci) => (
          <text key={col.type} x={PAD + ci * (NODE_W + COL_GAP) + NODE_W / 2} y={PAD + 4}
            textAnchor="middle" fontSize="9" fill="#64748b"
            style={{ textTransform: 'uppercase', letterSpacing: '0.12em' }}>
            {COLUMN_LABEL[col.type]}
          </text>
        ))}
        {graph.edges.map((e, i) => {
          const a = pos[e.from]; const b = pos[e.to]
          if (!a || !b) return null
          const x1 = a.x + NODE_W, y1 = a.y + NODE_H / 2
          const x2 = b.x, y2 = b.y + NODE_H / 2
          const mx = (x1 + x2) / 2
          return (
            <path key={i} d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
              fill="none" stroke="#334155" strokeWidth="1.5"
              markerEnd={`url(#arrow)`} />
          )
        })}
        <defs>
          <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7"
            markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 8 4 L 0 8 z" fill="#475569" />
          </marker>
        </defs>
        {graph.nodes.map((n) => {
          const p = pos[n.id]
          if (!p) return null
          const st = STATUS_STYLE[n.status] || STATUS_STYLE.ok
          return (
            <g key={n.id}>
              <rect x={p.x} y={p.y} width={NODE_W} height={NODE_H} rx="9"
                fill={st.fill} stroke={st.stroke} strokeWidth="1.5"
                className={n.status === 'broken' ? 'pulse-dot' : ''} />
              <text x={p.x + NODE_W / 2} y={p.y + NODE_H / 2 - 3} textAnchor="middle"
                fontSize="11" fontWeight="600" fill={st.text}>
                {n.label.length > 24 ? `${n.label.slice(0, 23)}…` : n.label}
              </text>
              <text x={p.x + NODE_W / 2} y={p.y + NODE_H / 2 + 11} textAnchor="middle"
                fontSize="8.5" fill="#64748b" style={{ textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                {n.status}
              </text>
            </g>
          )
        })}
      </svg>
      <div className="text-[11px] text-slate-400 mt-1">
        Blast radius:{' '}
        <b className="text-orange-300">{br.downstream_tables ?? 0}</b> downstream dataset(s) ·{' '}
        <b className="text-orange-300">{br.reports ?? 0}</b> report(s) ·{' '}
        <b className="text-orange-300">{br.agents ?? 0}</b> consuming agent(s)
      </div>
    </div>
  )
}
