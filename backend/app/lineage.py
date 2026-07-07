"""Structured lineage graphs for exception drilldowns: source system ->
broken table -> downstream tables -> report -> consuming agents, with a
blast-radius summary. Rendered by the frontend as an SVG DAG."""
from . import db

REPORT = "Credit Risk Daily Pack"

# table -> tables/reports derived from it (the domain's calc chain)
DOWNSTREAM = {
    "ratings_history": ["obligors"],
    "obligors": ["exposures_daily"],
    "facilities": ["exposures_daily"],
    "collateral": ["exposures_daily"],
    "exposures_daily": [REPORT],
    "gl_reconciliation": [REPORT],
    "limits_covenants": [REPORT],
}


def _consuming_agents(tables: set[str]) -> dict[str, set[str]]:
    """agent_id -> subset of `tables` it consumes (from telemetry refs)."""
    out: dict[str, set[str]] = {}
    for a in db.q("SELECT DISTINCT agent_id FROM agent_telemetry"):
        rows = db.q("SELECT DISTINCT upstream_data_refs_json FROM agent_telemetry "
                    "WHERE agent_id=?", (a["agent_id"],))
        refs = {r for row in rows for r in db.jload(row["upstream_data_refs_json"], [])}
        hit = refs & tables
        if hit:
            out[a["agent_id"]] = hit
    return out


def build_graph(exc: dict, detail: dict) -> dict:
    nodes, edges = [], []

    def add_node(nid, label, ntype, status):
        if not any(n["id"] == nid for n in nodes):
            nodes.append({"id": nid, "label": label, "type": ntype, "status": status})

    def add_edge(a, b):
        if a != b and not any(e["from"] == a and e["to"] == b for e in edges):
            edges.append({"from": a, "to": b})

    if exc["kind"] == "agent":
        broken_tables = set(detail.get("upstream_data_refs") or []) & set(DOWNSTREAM)
        agent_id = detail.get("agent_id", exc["source"])
        for t in sorted(broken_tables):
            conn = db.q1("SELECT name FROM connectors WHERE target_table=?", (t,))
            if conn:
                add_node(f"src:{t}", conn["name"], "source", "ok")
                add_edge(f"src:{t}", t)
            add_node(t, t, "table", "impacted")
            add_edge(t, agent_id)
        add_node(agent_id, agent_id, "agent", "broken")
        add_node(REPORT, REPORT, "report", "impacted")
        add_edge(agent_id, REPORT)
        impacted_tables = broken_tables
        agents = {agent_id}
    else:
        broken = detail.get("table")
        conn = db.q1("SELECT name FROM connectors WHERE target_table=?", (broken,))
        if conn:
            add_node(f"src:{broken}", conn["name"], "source", "ok")
            add_edge(f"src:{broken}", broken)
        add_node(broken, broken, "table", "broken")
        # walk the calc chain downstream
        impacted_tables, frontier = set(), [broken]
        while frontier:
            cur = frontier.pop()
            for nxt in DOWNSTREAM.get(cur, []):
                if nxt == REPORT:
                    add_node(REPORT, REPORT, "report", "impacted")
                    add_edge(cur, REPORT)
                elif nxt not in impacted_tables:
                    impacted_tables.add(nxt)
                    add_node(nxt, nxt, "table", "impacted")
                    add_edge(cur, nxt)
                    frontier.append(nxt)
        # agents consuming the broken or impacted tables
        agents = _consuming_agents({broken} | impacted_tables)
        for agent_id, consumed in sorted(agents.items()):
            status = "impacted" if broken in consumed else "ok"
            add_node(agent_id, agent_id, "agent", status)
            # draw the edge from the closest node the agent actually consumes
            src = broken if broken in consumed else sorted(consumed)[0]
            add_edge(src, agent_id)
        agents = set(agents)

    return {
        "nodes": nodes, "edges": edges,
        "blast_radius": {
            "downstream_tables": len([n for n in nodes
                                      if n["type"] == "table" and n["status"] == "impacted"]),
            "reports": len([n for n in nodes if n["type"] == "report"]),
            "agents": len([n for n in nodes if n["type"] == "agent"]),
        },
    }
