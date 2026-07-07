"""Content for the HTML user guide (rendered by user_guide.py).
Each entry: filename -> (lede, body html)."""

CONTENT = {}

CONTENT["index.html"] = (
    "RiskLens is one pane of glass for a credit-risk domain: the platform that watches the data "
    "also watches the AI agents that consume it. This guide walks every screen.",
    """
<h2>What you are looking at</h2>
<p>RiskLens demonstrates a four-stage maturity model — <b>Observability &rarr; Detection &rarr;
Diagnosis &rarr; Agentic Remediation</b> — over a synthetic credit-risk book (seed 42, no real data).
Data breaks and AI-agent degradation surface in the <a href="exceptions-feed.html">same exceptions
feed</a>, are diagnosed by the same engine (a live LLM citing operational runbooks), and are governed
by the same risk-gated, human-in-the-loop controls with a tamper-evident audit trail.</p>

<h2>Starting the app</h2>
<div class="step"><div class="n">1</div><div>Run <code>setup.ps1</code> once (Windows) or
<code>./setup.sh</code> (macOS/Linux). Prerequisites: Python 3.11+, Node 18+.</div></div>
<div class="step"><div class="n">2</div><div>Optionally set <code>ANTHROPIC_API_KEY</code> in your
terminal for live LLM diagnosis. Without it, the same engine serves clearly-labelled rule-based
explanations — nothing breaks.</div></div>
<div class="step"><div class="n">3</div><div>Run <code>run.ps1</code> / <code>./run.sh</code> and open
<code>http://localhost:5173</code>.</div></div>

<h2>The replay bar</h2>
<p>Everything in RiskLens happens on a <b>simulated clock</b> replaying ~12 business days
(2026-06-01 to 2026-06-12) of data batches and agent telemetry in arrival order. The bar at the top
controls it:</p>
<table>
<tr><th>Control</th><th>What it does</th></tr>
<tr><td><b>Play / Pause</b></td><td>Runs or freezes the clock. Pause at any moment — every drilldown
works at any simulated time.</td></tr>
<tr><td><b>Next event</b></td><td>Jumps the clock to the next scheduled event (a batch landing, an
agent run, a report publishing) and processes it.</td></tr>
<tr><td><b>Speed</b></td><td>Seconds of real time per simulated day (default 5s/day &asymp; a one-minute
full timeline).</td></tr>
<tr><td><b>Instant</b></td><td>Fast-forwards the whole timeline in a few seconds, building the complete
history. Useful for jumping straight to the end state.</td></tr>
<tr><td><b>Reset (&#10227;)</b></td><td>Returns to day one and clears everything the replay produced.
Source data and cached LLM diagnoses survive.</td></tr>
</table>
<p>The progress bar carries <b>event markers</b> — one dot per injected break (the red one is the
golden-path rating downgrade). Hover a dot to see when it lands and what it is; dots light up as the
clock passes them. Below the bar, a live <b>activity ticker</b> shows the latest detections,
executions and approvals as they happen — click an entry to jump straight to that exception.</p>
<p>Navigation is grouped by how you use the platform: <b>Monitor</b> (health, agents) &middot;
<b>Respond</b> (exceptions, actions, log) &middot; <b>Configure</b> (rules, connectors) &middot;
<b>Report</b>. Every drilldown has its own URL (e.g. <code>#/exceptions/EXC-1A2B</code>), so browser
back, refresh and link-sharing all work.</p>

<h2>A seven-minute tour</h2>
<div class="step"><div class="n">1</div><div>Open <a href="live-data-health.html">Live Data Health</a>
— all green — and press <b>Play</b>.</div></div>
<div class="step"><div class="n">2</div><div>Around day 4 the exposures feed misses its deadline: the
freshness <b>error budget burns on screen</b>, and a Low-tier exception later backfills itself.
The boring stuff handles itself.</div></div>
<div class="step"><div class="n">3</div><div>On day 5 a <b>rating downgrade lands but the obligor
master stays stale</b>, understating RWA. A High exception fires in the
<a href="exceptions-feed.html">Exceptions Feed</a>: open it to see the LLM diagnosis citing runbook
RB-007, the permitted-vs-blocked action evaluation, and the masked-before-LLM badge.</div></div>
<div class="step"><div class="n">4</div><div>Pivot to the <a href="ai-agent-fleet.html">AI Agent
Fleet</a>: the RWA calculation agent's <b>drift indicator has fired</b> — it consumed the stale-rating
break. The lineage graph traces source &rarr; tables &rarr; report &rarr; agent. One platform traced a
data break into AI degradation.</div></div>
<div class="step"><div class="n">5</div><div>Approve the High-tier fix in
<a href="agentic-actions.html">Agentic Actions</a>. RWA re-derives, the agent's blocked
"re-run with corrected input" action unblocks and executes autonomously, drift recovers, and the
<a href="remediation-log.html">hash-chained log</a> records every step.</div></div>
<div class="step"><div class="n">6</div><div>Quick hits: run the agent's <b>evals</b> (green post-fix),
and onboard the held-back limits &amp; covenants dataset live in
<a href="connectors.html">Connectors</a> — monitoring appears with zero manual rule-writing.</div></div>
<div class="step"><div class="n">7</div><div>Close in <a href="reports-views.html">Reports &amp;
Views</a>: generate the board pack and verify chain integrity live.</div></div>

<div class="tip"><b>Tooltips everywhere.</b> Anything with a dotted underline or an &#9432; icon has a
hover explanation. The UI teaches its own vocabulary.</div>
""")

CONTENT["live-data-health.html"] = (
    "Domain scorecards against the four RDARR metrics, live KPIs, and freshness SLA error budgets. "
    "Everything on this screen moves during replay.",
    """
<h2>KPI callouts</h2>
<table>
<tr><th>KPI</th><th>Meaning</th></tr>
<tr><td>Mean time to detect</td><td>Average hours from a break becoming effective (its business date)
to RiskLens raising the exception.</td></tr>
<tr><td>Mean time to resolve</td><td>Average hours from detection to verified resolution (the
originating detection rule re-ran clean).</td></tr>
<tr><td>Auto-remediated</td><td>Exceptions fixed without a human: Low tier silently, Medium flagged
for retrospective review.</td></tr>
<tr><td>FTE hours released</td><td>Simulated capacity release: 1.5 hours of manual investigation
avoided per auto-remediation.</td></tr>
<tr><td>Incidents reaching reports</td><td>Daily packs that published while High/Critical exceptions
were open — the number the board cares about.</td></tr>
</table>

<h2>Domain scorecards</h2>
<p>Each domain scores 100 per metric — <b>accuracy</b> (are values right?), <b>completeness</b>
(is everything there exactly once?), <b>timeliness</b> (did it land by deadline?),
<b>adaptability</b> (does the pipeline absorb change safely?) — minus a deduction for every open
exception mapped to that metric (low &minus;5 &middot; medium &minus;12 &middot; high &minus;25
&middot; critical &minus;40).</p>
<div class="tip"><b>Click any scorecard</b> to drill into the domain: the datasets behind it (with
their connectors and data contracts), every rule run against them with raised/open counts, and all
of the domain's exceptions — each clicking through to the full diagnosis.</div>

<h2>Configure layout</h2>
<p><b>Configure layout</b> lets you choose which domains and which metrics appear. The choice is
persisted per user and survives restarts.</p>

<h2>Freshness SLAs &amp; error budgets</h2>
<p>Each dataset has a deadline (e.g. <code>T+1 09:00</code>) and a target (e.g. 99% of days over a
30-day window). Misses consume the <b>error budget</b>: at 100% burn the budget is exhausted and every
further miss is an outright SLA breach. During the golden path, watch the exposures budget burn when
the day-3 feed arrives two days late.</p>
""")

CONTENT["ai-agent-fleet.html"] = (
    "Every AI agent operating in the domain publishes telemetry into RiskLens through one SDK "
    "decorator — including the platform's own diagnosis agent.",
    """
<h2>Fleet overview</h2>
<p>One tile per agent showing health, success rate, human override rate, cost today, and — for
metric-producing agents — the <b>drift indicator</b>. Health states:
<span class="badge b-green">HEALTHY</span> <span class="badge b-amber">DEGRADED</span>
<span class="badge b-red">PAUSED</span>.</p>
<table>
<tr><th>Agent</th><th>What it does</th></tr>
<tr><td>rwa-calc-agent</td><td>Computes portfolio RWA from exposures + latest ratings. It genuinely
recomputes from the database, so the golden-path stale rating causes real, measurable drift.</td></tr>
<tr><td>gl-recon-agent</td><td>Auto-matches GL breaks; occasionally fails or is overridden by
reviewers.</td></tr>
<tr><td>report-narrative-agent</td><td>Drafts risk commentary under masking guardrails.</td></tr>
<tr><td>diagnosis-agent</td><td>The platform's own LLM diagnosis engine — the observability platform
is itself observed.</td></tr>
</table>

<h2>Per-agent drilldown</h2>
<table>
<tr><th>Panel</th><th>What to look for</th></tr>
<tr><td>Output drift</td><td>The agent's computed RWA (orange) vs the risk system of record (blue).
Divergence &gt; 5% raises a drift exception linked to the upstream data break.</td></tr>
<tr><td>Confidence calibration</td><td>Stated confidence vs observed success per bin. Points below the
diagonal = overconfidence; a large gap raises its own exception.</td></tr>
<tr><td>Daily metrics</td><td>Success % and override % trends. A rising override rate is a leading
indicator of eroding trust and is monitored for spikes.</td></tr>
<tr><td>Upstream data dependencies</td><td>Tables the agent consumes, self-reported on every run.
This is the hook that links agent degradation to data lineage.</td></tr>
<tr><td>Guardrail events</td><td>Policy interceptions, e.g. attempts to include masked fields in
output. Clusters raise an exception proposing to pause the agent.</td></tr>
<tr><td>Recent runs</td><td>Raw telemetry: outcome, confidence, latency, tokens, cost, output
metric.</td></tr>
</table>

<h2>Run evals</h2>
<p>The <b>Run evals</b> button executes the agent's golden test set (20 input &rarr; expected cases)
on demand and shows the pass rate with per-case reasons — ongoing model performance monitoring in the
SR&nbsp;11-7 sense. On the golden path, rwa-calc-agent's pass rate is ~70% while the stale rating is
open and 100% after the fix.</p>

<h2>Plugging your own agent in</h2>
<p>Any team's agent joins the fleet with one decorator from <code>sdk/risklens_agent.py</code>, or by
POSTing OpenTelemetry-inspired events to <code>/api/v1/agent-telemetry</code>. The
<code>upstream_data_refs</code> field is what powers lineage.</p>
""")

CONTENT["exceptions-feed.html"] = (
    "The unified feed: data breaks and AI-agent degradation, one queue, one diagnosis engine, "
    "one set of controls.",
    """
<h2>Correlated incidents</h2>
<p>Related exceptions are clustered into <b>incidents</b> at the top of the feed — linked by lineage
(an agent exception tracing to its upstream data break) or by locality (same dataset and business
date). The golden path appears as a single incident spanning
<span class="badge b-sky">DATA &harr; AI</span>. Click any member chip to open it.</p>

<h2>The feed</h2>
<p>The feed is a work queue: triage tabs split it into <b>Needs approval</b> / <b>Open</b> /
<b>Resolved</b> / <b>All</b> (with live counts), rows carry a severity colour accent on their left
edge, and timestamps are relative to the simulated clock. Filter further by source (data / agent) and
severity. Column meanings:</p>
<table>
<tr><th>Column</th><th>Meaning</th></tr>
<tr><td>severity</td><td>Impact of the break itself, set by the detection rule.</td></tr>
<tr><td>kind</td><td>Data break or AI-agent degradation — same feed either way.</td></tr>
<tr><td>state</td><td>Position in the enforced lifecycle (see below).</td></tr>
<tr><td>tier</td><td>Risk gating of the <i>selected remediation action</i> — distinct from
severity.</td></tr>
</table>
<div class="tip"><b>Saved views:</b> name and save any filter combination; recall it from the chip
row. Views persist per user and survive restarts.</div>

<h2>Exception drilldown</h2>
<p>When an exception is awaiting approval, an <b>approval bar</b> sits directly under the title:
set your approver name and Approve / Reject / Modify without leaving the drilldown — the same
governed controls as the <a href="agentic-actions.html">Agentic Actions</a> panel, including
four-eyes progress on Critical items. The linked upstream data break in the lineage card is
clickable, as are exception IDs in the remediation log, incidents and activity ticker.</p>
<table>
<tr><th>Panel</th><th>What it shows</th></tr>
<tr><td>Diagnosis</td><td>Plain-language root cause with the <b>cited runbook entry</b> (retrieved by
BM25 from the ops corpus), confidence, and badges: <span class="badge b-green">DATA MINIMISED BEFORE
LLM</span> (names pseudonymised, amounts bucketed before anything left the platform) and LIVE LLM /
RULE-BASED (which engine path served it).</td></tr>
<tr><td>Lineage &amp; blast radius</td><td>A graph of source system &rarr; broken dataset &rarr;
downstream datasets &rarr; report &rarr; consuming agents. Broken nodes pulse red; the caption counts
the blast radius.</td></tr>
<tr><td>Affected records</td><td>Record ids in scope, financial/RWA impact, and — for contract
violations — the old-vs-new schema diff.</td></tr>
<tr><td>Action catalogue evaluation</td><td>Every catalogue action for this break type, marked
<span class="badge b-green">PERMITTED</span> or <span class="badge b-red">BLOCKED</span> with each
precondition's pass/fail reason evaluated against live data. <b>The AI selects from actions we
defined — it cannot invent a fix.</b></td></tr>
<tr><td>Risk-tier scoring</td><td>The four gating dimensions and the weighted total that produced the
tier.</td></tr>
<tr><td>Lifecycle</td><td>Every state transition with actor and timestamp, straight from the
hash-chained log.</td></tr>
</table>

<h2>The lifecycle</h2>
<p><code>DETECTED &rarr; TRIAGED &rarr; DIAGNOSED &rarr; ACTION_PROPOSED &rarr; [gate] &rarr;
EXECUTING &rarr; VERIFYING &rarr; RESOLVED</code>. If verification fails, reversible actions roll back
automatically and escalate; a human can REJECT or SUPPRESS (false positive) from any non-terminal
state. Illegal jumps are impossible in code, not just avoided.</p>
""")

CONTENT["detection-rules.html"] = (
    "Three sources of detection: built-in rules, checks auto-provisioned at onboarding, and rules "
    "your domain experts author from governed templates. Plus learned anomaly monitors.",
    """
<h2>Authoring a rule (New rule)</h2>
<div class="step"><div class="n">1</div><div>Name the rule and pick a <b>dataset</b> (dropdowns are
fed from live schema).</div></div>
<div class="step"><div class="n">2</div><div>Pick the <b>category</b> — the RDARR metric the rule
protects. It constrains the templates: <b>accuracy</b> &rarr; value range &middot;
<b>completeness</b> &rarr; null-rate / uniqueness &middot; <b>timeliness</b> &rarr;
freshness.</div></div>
<div class="step"><div class="n">3</div><div>Fill the template parameters (column, bounds,
thresholds) and pick a severity.</div></div>
<div class="step"><div class="n">4</div><div><b>Test rule (dry run)</b> evaluates against live data
right now — breach count and sample records, nothing saved, no exception raised.</div></div>
<div class="step"><div class="n">5</div><div><b>Save &amp; activate.</b> The rule evaluates every
replay tick from then on. Toggle it off or delete it any time.</div></div>
<div class="warn"><b>Governed by design:</b> rules are composed from templates, never free-form SQL,
and every definition is validated against live schema before anything executes. When a user rule
breaches, the remediation is a <b>data-quality task routed to the dataset steward</b> — user-authored
rules never auto-mutate data.</div>

<h2>Built-in rules</h2>
<p>The platform's configured rules (thresholds live in <code>config/detection_rules.yaml</code>, not
code): freshness, orphaned records, rating staleness, collateral valuation gaps, GL reconciliation,
duplicates, schema drift (contract violations), timezone inconsistencies — plus the four agent
monitors (drift, calibration, override spikes, guardrail clusters). Each row shows how many
exceptions the rule has raised and how many remain open.</p>

<h2>Learned anomaly monitors</h2>
<p>The third layer needs no thresholds at all: baselines (mean &plusmn; std per business date) are
<b>learned from each dataset's own history</b>, and any metric deviating beyond the z-score limit
raises an anomaly exception. On the demo timeline the retry-duplicate batch is caught twice — once by
the duplicates rule, once by the volume monitor that nobody configured. The table shows each
monitor's current learned baseline, the latest observation and its z-score.</p>

<h2>Auto-provisioned checks</h2>
<p>Datasets onboarded through the <a href="connectors.html">Add Dataset wizard</a> automatically get
completeness, freshness and uniqueness checks — zero manual rule-writing. They are listed here
read-only.</p>
""")

CONTENT["agentic-actions.html"] = (
    "The governance surface: what the platform wants to do, what it did autonomously, and the "
    "human controls in between.",
    """
<h2>Risk tiers</h2>
<table>
<tr><th>Tier</th><th>Behaviour</th></tr>
<tr><td><span class="badge b-green">LOW</span></td><td>Auto-remediates silently; logged.</td></tr>
<tr><td><span class="badge b-sky">MEDIUM</span></td><td>Auto-remediates, flagged for retrospective
review.</td></tr>
<tr><td><span class="badge b-amber">HIGH</span></td><td>Proposed; holds for explicit human
approval.</td></tr>
<tr><td><span class="badge b-red">CRITICAL</span></td><td>Recommend only — human-initiated, with
<b>two distinct approvers</b> (four-eyes).</td></tr>
</table>
<p>The tier scores the <i>selected action in context</i> across four dimensions (regulatory
materiality, financial materiality + irreversibility, model confidence, data sensitivity) configured
in <code>config/risk_gating.yaml</code> — thresholds change behaviour with no code changes.</p>

<h2>Proposed — awaiting approval</h2>
<p>Each card shows the proposed catalogue action, the diagnosis rationale with its runbook citation,
and the scoring breakdown. Your options:</p>
<table>
<tr><th>Button</th><th>Effect</th></tr>
<tr><td><b>Approve &amp; execute</b></td><td>Records your approval (set your name in <b>Approving
as</b>), executes the action, verifies the fix, and resolves or rolls back. Critical actions show
<i>Approve (1 of 2)</i> — a second, <b>different</b> approver must complete it; a repeat approval by
the same person is rejected.</td></tr>
<tr><td><b>Reject</b></td><td>Closes the proposal; the exception moves to REJECTED.</td></tr>
<tr><td><b>Modify</b></td><td>Swap to a <i>different permitted action</i> — the dropdown only offers
actions whose preconditions passed. Never free text.</td></tr>
</table>

<h2>Executed autonomously</h2>
<p>Low/Medium actions that ran without a human, each verified post-execution. Medium entries carry a
"flagged for retrospective review" marker. Escalated items (verification failed &rarr; automatic
rollback) appear in their own list.</p>

<h2>Gating what-if simulator</h2>
<p>Before touching the gating config, test it: adjust the three tier thresholds and <b>Simulate
against this session</b>. Every gated action from the session is replayed against the proposed
thresholds, showing exactly which decisions would have needed more (or less) human oversight. The
simulation is read-only — apply for real by editing <code>config/risk_gating.yaml</code>.</p>
""")

CONTENT["remediation-log.html"] = (
    "The append-only, hash-chained audit trail: every detection, transition, execution, approval, "
    "verification and rollback.",
    """
<h2>How the chain works</h2>
<p>Each row stores <code>sha256(previous_row_hash + payload)</code>. Editing or deleting any
historical row breaks verification from that point forward — the log is tamper-evident by
construction, not by policy. The header badge shows live chain status; <b>Verify chain now</b>
recomputes every hash on demand (do it in front of the audience).</p>

<h2>Reading the log</h2>
<table>
<tr><th>Event type</th><th>Meaning</th></tr>
<tr><td><code>exception_detected</code></td><td>A break entered the feed.</td></tr>
<tr><td><code>state_transition</code></td><td>A lifecycle move, with from &rarr; to, actor and
reason.</td></tr>
<tr><td><code>action_executed</code></td><td>A remediation ran — the payload carries the
<b>before / after</b> summary.</td></tr>
<tr><td><code>human_approval</code></td><td>Who approved what, including <i>n of m</i> for four-eyes
approvals.</td></tr>
<tr><td><code>verification_passed / _failed</code></td><td>The post-execution check re-running the
originating rule.</td></tr>
<tr><td><code>rollback_executed</code></td><td>A failed remediation was automatically reversed before
escalation.</td></tr>
</table>
<div class="tip"><b>Every row shows the first 8 characters of its hash.</b> The full chain is exposed
at <code>/api/remediation-log</code> for auditors.</div>
""")

CONTENT["connectors.html"] = (
    "All data enters RiskLens through the pluggable connector framework — nothing is hardwired. "
    "This is also where new datasets are onboarded live.",
    """
<h2>The registry</h2>
<p>Each connector shows its type, source, target domain and table, schedule, last sync and health:</p>
<table>
<tr><th>Type</th><th>What it does</th></tr>
<tr><td><code>file_drop</code></td><td>Watches a folder for CSV batches (the exposures feed). Late
batches are <b>staged</b>, not auto-loaded — backfill is an explicit, gated remediation.</td></tr>
<tr><td><code>rest_api</code></td><td>Polls a source-system API (the simulated CreditMaster serves
obligors and ratings).</td></tr>
<tr><td><code>database</code></td><td>Reads an upstream database (facilities, collateral, GL
recon).</td></tr>
</table>
<p>Every inbound batch header is validated against the dataset's <b>data contract</b>. A mismatch —
like the mid-timeline <code>drawn_amount &rarr; drawn_amt</code> rename — holds the batch and raises
a schema-drift exception with an old-vs-new diff.</p>

<h2>Add Dataset wizard</h2>
<div class="step"><div class="n">1</div><div>Pick the connector type and point at the source. The
limits &amp; covenants extract is held back from the initial load precisely for this demo
moment.</div></div>
<div class="step"><div class="n">2</div><div><b>Schema inference</b>: types, null profile, candidate
keys and candidate foreign keys (probed against known masters) are inferred from the data.</div></div>
<div class="step"><div class="n">3</div><div><b>Provision</b>: a versioned data contract is registered
and baseline health checks — completeness, freshness, uniqueness — are auto-provisioned. Monitoring
appears with zero manual rule-writing.</div></div>

<h2>Data contracts / schema registry</h2>
<p>Versioned agreements per dataset: columns, types, nullability, keys and a freshness expectation.
Contracts are the gate that makes schema drift a governed event instead of a silent breakage.</p>
""")

CONTENT["reports-views.html"] = (
    "Board pack export, the scheduled-report simulation, and your saved views.",
    """
<h2>Board pack</h2>
<p><b>Generate board pack</b> produces a dated, board-ready HTML snapshot: KPI summary, RDARR
scorecards, top open exceptions, agent fleet summary, and recent remediation activity with live
chain-integrity status. It opens in a new tab and is stamped into the archive.</p>

<h2>Scheduled reports</h2>
<p>During replay, a scheduled-report simulation stamps a pack into the archive at 17:00 every
simulated day — the entries marked <span class="badge b-sky">scheduled</span>. On-demand packs are
marked <span class="badge b-green">on demand</span>.</p>

<h2>Saved views</h2>
<p>All views saved from the <a href="exceptions-feed.html">Exceptions Feed</a> are listed and managed
here. They are stored per user in the database and survive restarts.</p>

<h2>Scorecard layout</h2>
<p>Your Live Data Health layout (chosen domains and metrics) is configured on the
<a href="live-data-health.html">health view</a> itself and persisted the same way.</p>
""")

CONTENT["glossary.html"] = (
    "The platform vocabulary in one place.",
    """
<table>
<tr><th>Term</th><th>Definition</th></tr>
<tr><td>RDARR metrics</td><td>Accuracy, completeness, timeliness, adaptability — the four health
dimensions each domain is scored on (BCBS 239-aligned).</td></tr>
<tr><td>Exception</td><td>One detected break — data or AI — with a stable fingerprint, driven through
the enforced lifecycle.</td></tr>
<tr><td>Incident</td><td>A cluster of correlated exceptions (linked by lineage or by shared dataset
and business date).</td></tr>
<tr><td>Severity vs tier</td><td>Severity classifies the break's impact; the tier gates the selected
<i>remediation action</i> (Low/Medium auto, High approval, Critical human-initiated).</td></tr>
<tr><td>Action catalogue</td><td>The enumerated set of remediations the platform can ever take
(<code>config/actions.yaml</code>). The LLM selects from it; it cannot invent a fix.</td></tr>
<tr><td>Precondition</td><td>A named predicate evaluated against live data state that permits or
blocks a catalogue action for a specific exception.</td></tr>
<tr><td>Four-eyes</td><td>Maker-checker control: Critical actions need two approvals from different
people; repeat approvals by the same person are rejected.</td></tr>
<tr><td>Verification</td><td>The post-execution check (re-running the originating rule, or confirming
the task/hold/pause the action claimed). Failure triggers automatic rollback and escalation.</td></tr>
<tr><td>Hash chain</td><td>The append-only remediation log where each row stores
<code>sha256(prev_hash + payload)</code> — tamper-evident by construction.</td></tr>
<tr><td>Data contract</td><td>A versioned schema agreement per dataset; inbound batches are validated
against it and violations surface as schema-drift exceptions.</td></tr>
<tr><td>Error budget</td><td>Allowed SLA misses over a rolling window; burn = misses &divide;
allowance.</td></tr>
<tr><td>Learned anomaly monitor</td><td>A detector whose baseline (mean/std) is learned from the
dataset's own history — no configured threshold.</td></tr>
<tr><td>Drift</td><td>Divergence between an agent's computed output and the risk system of record for
the same snapshot.</td></tr>
<tr><td>Calibration</td><td>Stated confidence vs observed success; a persistent gap means
overconfidence.</td></tr>
<tr><td>Override rate</td><td>Share of agent runs where a human overrode the output — a leading
indicator of eroding trust.</td></tr>
<tr><td>Evals</td><td>An agent's golden test set (20 input &rarr; expected cases), runnable on demand;
pass rates feed agent health (SR 11-7 ongoing monitoring).</td></tr>
<tr><td>Masking / data minimisation</td><td>Pseudonymising party names and bucketing amounts before
any exception context reaches the LLM.</td></tr>
<tr><td>Runbook citation</td><td>The retrieved ops runbook entry the diagnosis relied on — the
credibility signal of the diagnosis engine.</td></tr>
<tr><td>Replay</td><td>The demo mechanism: batches and telemetry played back on a simulated clock at
adjustable speed.</td></tr>
</table>
""")
