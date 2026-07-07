# RiskLens — Demo Runbook (7-minute golden path)

**Audience:** senior bank leadership.
**Pitch in one line:** *one pane of glass — the platform that watches the data
also watches the AI agents; both are diagnosed by the same engine and governed
by the same risk-gated human-in-the-loop controls.*

---

## Pre-flight (do this before the room fills up)

1. `ANTHROPIC_API_KEY` set in the environment; start with `.\run.ps1`.
   UI at **http://localhost:5173**, API at :8000.
2. **Warm the diagnosis cache** (makes live diagnoses instant AND is the
   fallback if the API drops mid-demo — the cache survives resets):
   - Click **Instant** on the replay bar (fast-forwards the whole timeline;
     the High-severity exceptions get live LLM diagnoses and cache them).
   - Click **Reset** (⟲). Timeline returns to day 1; the cache keeps the
     LLM results.
3. Confirm the header badge says **CHAIN VERIFIED** and the replay bar shows
   **2026-06-01**. Speed **5s/day** is right for a 7-minute walkthrough
   (pause freely while talking).
4. Keep this runbook on a second screen.

**Timeline cheat sheet** (sim dates; breaks land the morning after their
business date):

| Sim day | What happens |
|---|---|
| Jun 2 | Collateral correction feed → Medium, auto-remediates (task) |
| Jun 4 09:00 | Day-3 exposures missed T+1 deadline → Low exception, budget burns |
| Jun 5 06:30 | Late batch arrives → backfill auto-executes; orphans land → quarantined |
| Jun 5 07–08 | **CreditWatch downgrade lands → rating-staleness HIGH fires; rwa-calc-agent drift fires** |
| Jun 6–7 | GL recon breaks (High + Critical), guardrail cluster, override spike |
| Jun 8–9 | Duplicates (auto-dedupe), schema drift (auto-remap), timezone (auto-normalise) |

---

## The walkthrough

### Beat 1 — Baseline (0:00–0:45) · *Live Data Health*

- Open **Live Data Health**. Everything green, KPIs at baseline, SLA budgets
  at 0%.
- Say: *"Six domains scored on the four RDARR metrics — accuracy,
  completeness, timeliness, adaptability. Every number you'll see moves live."*
- Press **Play**.

### Beat 2 — The boring stuff handles itself (0:45–2:00)

- Around **Jun 4** the *Credit Exposures* card's timeliness dips and the
  **exposures freshness budget burns on screen** (SLA table at the bottom).
- Open **Exceptions Feed**: the Low-tier late-feed exception is there. By
  **Jun 5** it flips to RESOLVED on its own — the batch arrived, the
  backfill precondition passed, it auto-executed and verified.
- Open **Remediation Log** briefly: backfill + quarantine entries, each with
  a hash link. Say: *"Low tier auto-remediates silently, Medium auto-remediates
  flagged for review — the boring stuff handles itself, and every step lands
  in a tamper-evident log."*

### Beat 3 — The golden break (2:00–3:30) · *Exceptions Feed*

- **Pause** once the **rating-staleness HIGH** exception appears (Jun 5).
- Click into it. Walk the left column top to bottom:
  - **Diagnosis** — live LLM, plain language, **cites runbook RB-007**,
    medium-high confidence, **"DATA MINIMISED BEFORE LLM"** badge
    (*"obligor names pseudonymised, amounts bucketed before anything reaches
    the model"*).
  - **Action catalogue evaluation** — every catalogue action for this break
    type, marked **PERMITTED / BLOCKED** with the precondition that decided
    it. The model selected `apply_current_rating_rederive_rwa`.
  - Talking point: *"The AI chooses from actions we defined — it cannot
    invent a fix. Preconditions were evaluated against live data one second
    before you looked."*
  - Note the quantified **RWA impact** — the stale BBB is understating RWA by
    billions because RWA is internally consistent with PD/LGD/EAD.

### Beat 4 — The money shot (3:30–4:45) · *AI Agent Fleet*

- Pivot to **AI Agent Fleet**: **rwa-calc-agent** tile shows **DEGRADED**
  with **drift ~8%**.
- Click in: the drift chart shows the agent's computed RWA (orange) pulling
  away from the booked baseline (blue) on Jun 5 — *because the agent ingested
  the CreditWatch downgrade that the master hasn't applied.*
- Back in the exception drilldown (or via Exceptions Feed → the agent drift
  exception): the **lineage strip** reads
  `CreditWatch → ratings_history/obligors → RWA aggregation → Credit Risk
  Daily Pack → rwa-calc-agent`, with the linked upstream fingerprint.
- Say it slowly: *"**One platform traced a data break into AI degradation.**
  Same feed, same diagnosis engine, same controls."*
- Point at the drift exception's action evaluation:
  `rerun_agent_corrected_input` is **BLOCKED** — *"upstream data break must be
  RESOLVED first — a cross-exception dependency the platform enforces."*
- Bonus if asked: the **diagnosis-agent** tile — the platform's own LLM engine
  publishes telemetry into the same fleet view. The observer is observed.

### Beat 5 — Governed remediation (4:45–5:45) · *Agentic Actions*

- Open **Agentic Actions**. Left: *Proposed — awaiting approval*; right:
  *Executed autonomously*.
- The staleness card shows the **risk-tier scoring breakdown** (regulatory
  materiality 4 — it feeds RWA; financial materiality; model confidence; data
  sensitivity). *"High tier: propose and hold for explicit human approval —
  SR 11-7 challenge and approval."*
- Click **Approve & execute**. Within a tick: EXECUTING → VERIFYING →
  RESOLVED (the originating detection rule re-ran and came back clean).
- Press **Play** (or **Next event**): the drift exception's blocked action is
  re-evaluated, now permitted, executes at **Medium** autonomously — drift on
  the agent tile collapses to ~0%. MTTR on Live Data Health ticks down.
- Show the **Remediation Log**: approval, execution with before/after RWA,
  verification, all hash-chained.

### Beat 6 — Quick hits (5:45–6:45)

- **Agent Fleet → rwa-calc-agent → Run evals**: pass rate **green (100%)**
  post-fix (*"20 golden cases per agent — ongoing model performance
  monitoring, SR 11-7 style. Pre-fix this was 70% — the stale rating was
  failing the Meridian cases"*).
- **Connectors → Add dataset**: the limits & covenants extract was held back
  for exactly this moment. Step through: connector type → source →
  **schema inference** (types, null profile, candidate key `covenant_id`, FK
  to `facilities`) → **Provision**: completeness/freshness/uniqueness checks
  and a proposed **data contract v1** appear with zero manual rule-writing.
- While in Connectors, point at the contracts panel and the earlier
  **schema-drift** exception (Exceptions Feed): *"a source renamed a column
  mid-stream; the batch was held at the gate as a contract violation, the
  rename was confidently mapped and remediated under governance."*

### Beat 7 — Close (6:45–7:00) · *Reports & Views*

- **Reports & Views → Generate board pack** — a dated, board-ready snapshot
  opens: KPIs, scorecards, open exceptions, fleet summary, chain status.
  Note the **scheduled** packs stamped daily during replay.
- **Remediation Log → Verify chain now** — *"every state transition,
  execution, approval and rollback in this session, hash-chained and
  verified live."*
- Close: *"Observability, detection, diagnosis, agentic remediation — for the
  data **and** the AI that consumes it. One pane of glass."*

---

## Recovery steps

| Symptom | Action |
|---|---|
| **Live LLM call fails / no network** | Nothing to do — diagnosis serves the cached LLM result from pre-flight (instant), or a clearly-labelled rule-based explanation citing the same runbook. The UI badge shows which path served it. |
| Replay ran past the beat you wanted | **Pause**, talk over the current state — every drilldown works at any sim time. To restart: **Reset**, then **Instant** is your safety net (rebuilds the end-state in ~15s, cache makes diagnoses instant). |
| You forgot pre-flight and diagnosis is slow | It runs in a background worker — keep talking for ~5 seconds; the drilldown fills in live (that's a feature: "diagnosis just completed"). |
| Approved something by accident | Use Exceptions Feed → the item's lifecycle shows exactly what happened; frame it as the audit trail working. Reset if needed. |
| Backend restarted mid-demo | State survives restarts (SQLite). Re-run `.\run.ps1`; the replay resumes paused at the same sim time. |
| Question: "is this real retrieval?" | Yes — BM25 over an 18-entry ops runbook corpus including red herrings; the credibility signal is the citation, not the retrieval tech. |
| Question: "what if the LLM picks a bad action?" | Show the drilldown's blocked actions: selections outside the permitted set are rejected, retried once, then fall back to manual recommendation with the raw suggestion logged. There is also a test for it. |
