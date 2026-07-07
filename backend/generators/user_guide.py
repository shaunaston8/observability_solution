"""Generates the multi-page HTML user guide into docs/user_guide/.
Pages align one-to-one with the app's views. Re-run after UI changes:
    python -m backend.generators.user_guide
Served by the backend at /guide (linked from the app header)."""
from pathlib import Path

from ..app import config

OUT = config.ROOT / "docs" / "user_guide"

STYLE = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: #020617; color: #e2e8f0;
  font-family: "Segoe UI", system-ui, sans-serif; line-height: 1.65; }
.layout { display: flex; min-height: 100vh; }
nav { width: 250px; flex-shrink: 0; background: #0b1220; border-right: 1px solid #1e293b;
  padding: 22px 14px; position: sticky; top: 0; height: 100vh; overflow-y: auto; }
nav .brand { font-size: 19px; font-weight: 700; color: #fff; margin-bottom: 2px; }
nav .sub { font-size: 10px; text-transform: uppercase; letter-spacing: 0.14em;
  color: #64748b; margin-bottom: 20px; }
nav a { display: block; padding: 7px 12px; margin: 2px 0; border-radius: 8px;
  color: #94a3b8; text-decoration: none; font-size: 13px; }
nav a:hover { background: #12203a; color: #e2e8f0; }
nav a.active { background: #082f49; color: #7dd3fc; border: 1px solid #0c4a6e; }
nav .section { font-size: 10px; text-transform: uppercase; letter-spacing: 0.12em;
  color: #475569; margin: 18px 12px 6px; }
main { flex: 1; padding: 40px 56px; max-width: 900px; }
h1 { font-size: 26px; margin: 0 0 6px; color: #f8fafc; }
.lede { color: #94a3b8; font-size: 14px; margin-bottom: 28px; }
h2 { font-size: 16px; color: #7dd3fc; margin: 34px 0 10px; text-transform: uppercase;
  letter-spacing: 0.1em; border-bottom: 1px solid #1e293b; padding-bottom: 6px; }
h3 { font-size: 14px; color: #e2e8f0; margin: 20px 0 6px; }
p, li { font-size: 13.5px; color: #cbd5e1; }
code { background: #12203a; border: 1px solid #1e293b; border-radius: 5px;
  padding: 1px 6px; font-size: 12px; color: #93c5fd; }
table { border-collapse: collapse; width: 100%; font-size: 13px; margin: 10px 0 18px; }
th { text-align: left; color: #94a3b8; font-weight: 600; padding: 7px 10px;
  border-bottom: 1px solid #334155; }
td { padding: 7px 10px; border-bottom: 1px solid #14203a; vertical-align: top; }
.tip { background: #082f49; border: 1px solid #0c4a6e; border-left: 3px solid #38bdf8;
  border-radius: 8px; padding: 12px 16px; margin: 14px 0; font-size: 13px; }
.tip b { color: #7dd3fc; }
.warn { background: #431407; border: 1px solid #7c2d12; border-left: 3px solid #f97316;
  border-radius: 8px; padding: 12px 16px; margin: 14px 0; font-size: 13px; }
.warn b { color: #fdba74; }
.step { display: flex; gap: 12px; margin: 10px 0; }
.step .n { flex-shrink: 0; width: 24px; height: 24px; border-radius: 99px; background: #0c4a6e;
  color: #7dd3fc; font-weight: 700; font-size: 12px; display: flex;
  align-items: center; justify-content: center; margin-top: 2px; }
.badge { display: inline-block; padding: 1px 9px; border-radius: 99px; font-size: 11px;
  font-weight: 600; border: 1px solid; }
.b-green { color: #4ade80; border-color: #14532d; background: #052e16; }
.b-amber { color: #fbbf24; border-color: #713f12; background: #3b2404; }
.b-red { color: #f87171; border-color: #7f1d1d; background: #3f0d0d; }
.b-sky { color: #7dd3fc; border-color: #0c4a6e; background: #082f49; }
footer { margin-top: 48px; padding-top: 14px; border-top: 1px solid #1e293b;
  color: #475569; font-size: 11px; display: flex; justify-content: space-between; }
footer a { color: #64748b; }
"""

PAGES = [
    ("index.html", "Getting Started", "start"),
    ("live-data-health.html", "Live Data Health", "views"),
    ("ai-agent-fleet.html", "AI Agent Fleet", "views"),
    ("exceptions-feed.html", "Exceptions Feed", "views"),
    ("detection-rules.html", "Detection Rules", "views"),
    ("agentic-actions.html", "Agentic Actions", "views"),
    ("remediation-log.html", "Remediation Log", "views"),
    ("connectors.html", "Connectors", "views"),
    ("reports-views.html", "Reports & Views", "views"),
    ("glossary.html", "Glossary", "reference"),
]

SECTIONS = {"start": "Start here", "views": "The seven views", "reference": "Reference"}


def _nav(active: str) -> str:
    out, last_section = [], None
    for fname, title, section in PAGES:
        if section != last_section:
            out.append(f'<div class="section">{SECTIONS[section]}</div>')
            last_section = section
        cls = ' class="active"' if fname == active else ""
        out.append(f'<a href="{fname}"{cls}>{title}</a>')
    return "\n".join(out)


def _page(fname: str, title: str, lede: str, body: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · RiskLens User Guide</title>
<link rel="stylesheet" href="style.css"></head><body>
<div class="layout">
<nav><div class="brand">RiskLens</div><div class="sub">User Guide</div>
{_nav(fname)}
</nav>
<main>
<h1>{title}</h1>
<div class="lede">{lede}</div>
{body}
<footer><span>RiskLens &mdash; Credit Risk Data &amp; AI Observability (prototype, synthetic data)</span>
<span><a href="index.html">Guide home</a></span></footer>
</main></div></body></html>"""


def build():
    from .guide_content import CONTENT
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "style.css", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(STYLE)
    for fname, title, _ in PAGES:
        lede, body = CONTENT[fname]
        with open(OUT / fname, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_page(fname, title, lede, body))
    return [p[0] for p in PAGES]


if __name__ == "__main__":
    pages = build()
    print(f"User guide generated: {len(pages)} pages in {OUT}")
