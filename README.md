# RiskLens — Unified Data & AI Observability for Credit Risk

A demo-ready prototype of **one pane of glass** for a credit-risk domain: data
breaks and AI-agent degradation surface in the same exceptions feed, are
diagnosed by the same engine (live LLM + runbook retrieval), and are governed
by the same risk-gated, human-in-the-loop remediation controls. It
operationalises the four-stage maturity model —
**Observability → Detection → Diagnosis → Agentic Remediation** — from the
board-approved *AI-Enabled Data Observability for Risk Reporting* business
case. Synthetic data only (seed 42).

## Quickstart

Prerequisites: **Python 3.11+**, **Node 18+**, and (recommended, for live LLM
diagnosis) **`ANTHROPIC_API_KEY`** in the environment. Without a key the same
diagnosis engine serves clearly-labelled rule-based explanations — nothing
breaks.

```powershell
# Windows
.\setup.ps1          # one-shot: venv + deps + dataset + frontend deps
.\run.ps1            # one-shot: API :8000 + UI :5173, opens the browser
```

```bash
# macOS / Linux
./setup.sh && ./run.sh
```

Then open **http://localhost:5173**, press **Play** on the replay bar, and
follow [`docs/demo_runbook.md`](docs/demo_runbook.md) for the 7-minute
golden-path walkthrough. An end-user guide is served in-app at
**http://localhost:5173/guide/** (source: `docs/user_guide/`). Developers
picking up the build should start with [`docs/TECHNICAL.md`](docs/TECHNICAL.md)
— components, dependencies, the tick pipeline, and the critical invariants —
and [`docs/PRODUCTIONIZATION.md`](docs/PRODUCTIONIZATION.md) for the
prioritised path from proof of concept to production.

Tests (31 acceptance tests mapped to the spec's criteria):

```
.venv\Scripts\python -m pytest backend/tests -q
```

## Architecture

```
                       SIMULATED SOURCE SYSTEMS (all synthetic, seed 42)
   ┌──────────────────┐  ┌──────────────────────┐  ┌───────────────────────┐
   │ Exposure warehouse│  │ CreditMaster REST API│  │ Upstream SQLite DB    │
   │ CSV file drop     │  │ /source-api/…        │  │ (facilities/collateral│
   │ data/file_drop/   │  │ obligors + ratings   │  │  /GL recon)           │
   └────────┬─────────┘  └──────────┬───────────┘  └──────────┬────────────┘
            │ file_drop              │ rest_api                │ database
   ┌────────▼────────────────────────▼────────────────────────▼────────────┐
   │            CONNECTOR FRAMEWORK  (pluggable, registry, wizard)         │
   │   contract validation on every batch · late batches staged · schema   │
   │   inference + auto-provisioned checks for onboarded datasets          │
   └────────────────────────────────┬───────────────────────────────────--─┘
                                    ▼
   ┌────────────────────────────────────────────────────────────────────---┐
   │  ANALYTICS STORE (SQLite, survives restarts)                          │
   │  obligors · facilities · exposures_daily · collateral · ratings ·     │
   │  gl_recon · limits_covenants · agent_telemetry · exceptions · chain   │
   └────┬──────────────────────┬──────────────────────────┬──────────────--┘
        ▼                      ▼                          ▲ POST /api/v1/agent-telemetry
   ┌─────────────┐   ┌────────────────────┐   ┌───────────┴────────────────┐
   │ DETECTION   │   │ SLA / ERROR BUDGETS│   │ AI AGENT FLEET (via SDK)   │
   │ 8 data rules│   │ freshness T+1 09:00│   │ rwa-calc · gl-recon ·      │
   │ 4 agent     │   │ budget burn        │   │ report-narrative ·        │
   │ rules       │   └────────────────────┘   │ diagnosis-agent (self!)    │
   └────┬────────┘                            └────────────────────────────┘
        ▼  fingerprint-deduped exceptions (data + agent, ONE feed)
   ┌───────────────────────────────────────────────────────────────────────┐
   │ WORKFLOW ENGINE — enforced lifecycle state machine                    │
   │ DETECTED→TRIAGED→DIAGNOSED→ACTION_PROPOSED→[gate]→EXECUTING→          │
   │ VERIFYING→RESOLVED  (fail: →ROLLBACK→ESCALATED; any→REJECT/SUPPRESS)  │
   │                                                                       │
   │  DIAGNOSIS: mask (pseudonyms+buckets) → BM25 top-2 runbooks →         │
   │  Anthropic claude-sonnet-4-6, structured JSON, PERMITTED actions only │
   │  → validate → cache (own DB) → rule-based fallback                    │
   │                                                                       │
   │  ACTION CATALOGUE (config/actions.yaml, 12 actions) + named           │
   │  preconditions vs live state → permitted set. LLM cannot invent fixes.│
   │                                                                       │
   │  RISK GATING (config/risk_gating.yaml): Low auto · Medium auto+flag · │
   │  High approve · Critical human-initiated. Post-exec verification      │
   │  re-runs the originating rule; auto-rollback on failure.              │
   └───────────────┬───────────────────────────────────────────────────────┘
                   ▼ every event
   ┌──────────────────────────────┐    ┌──────────────────────────────────┐
   │ HASH-CHAINED REMEDIATION LOG │    │ REPLAY ENGINE                    │
   │ sha256(prev_hash+payload)    │    │ 1 day / N sec · play/pause/jump  │
   │ verify endpoint + UI badge   │    │ /instant · fires fleet + reports │
   └──────────────────────────────┘    └──────────────────────────────────┘
                   ▲
   FastAPI (:8000) ─ React/Vite/Tailwind UI (:5173): Live Data Health ·
   AI Agent Fleet · Exceptions Feed · Agentic Actions · Remediation Log ·
   Connectors (+Add Dataset wizard) · Reports & Views
```

### The golden-path causal chain (what the demo proves)

1. **Day 3 business date** exposures land T+2 → freshness SLA burns, a
   **Low-tier** exception waits for the batch, then auto-backfills — logged.
2. **Day 5**: CreditWatch downgrades *Meridian Industrial Holdings* BBB→CCC in
   `ratings_history`; the obligor master stays stale, so booked **RWA is
   quantifiably understated** (RWA = EAD × LGD × K(PD), K = min(12.5·√PD, 12.5)).
   A **High** exception fires; the LLM cites runbook **RB-007** and selects
   `apply_current_rating_rederive_rwa` from the permitted set.
3. **rwa-calc-agent** genuinely recomputes RWA from `ratings_history` — its
   output now diverges ~8% from the system of record → **drift exception**
   fires with lineage `CreditWatch → ratings_history/obligors → RWA →
   rwa-calc-agent`, linked to the upstream break's fingerprint.
4. Human approves the High-tier fix → RWA re-derived → the drift exception's
   blocked `rerun_agent_corrected_input` precondition
   (*upstream_data_break_resolved*) now passes → auto-executes at Medium →
   drift recovers, evals go 0.7 → 1.0. **One platform traced a data break into
   AI degradation and healed both.**

## Project structure

```
backend/
  app/            FastAPI app, SQLite layer, KPIs/scorecards
  connectors/     framework (file_drop, rest_api, database), contracts, onboarding
  detection/      rule engine + SLA error budgets
  diagnosis/      masking, BM25 retrieval, LLM w/ constrained selection, cache, worker
  workflow/       state machine, action catalogue eval, gating, executors, hash chain
  agent_telemetry/ ingestion API, fleet simulator, metrics, eval harness
  replay/         scenario replay engine
  reports/        board pack export
  generators/     seeded dataset + 8 injected breaks + runbook corpus
  tests/          31 acceptance tests
frontend/         React + Vite + Tailwind (7 views)
sdk/risklens_agent.py   the one-decorator agent telemetry SDK (<100 lines)
config/           actions.yaml · risk_gating.yaml · detection_rules.yaml ·
                  slas.yaml · contracts/*.json
data/             sources, file drop, manifest, runbooks, reports archive
docs/demo_runbook.md    presenter script
```

## Key design decisions

- **The LLM never invents remediation actions.** Every action exists in
  `config/actions.yaml` before the LLM is involved; preconditions are named
  predicates evaluated against live state; the API response schema *enums*
  the permitted ids; out-of-set selections are rejected, retried once, then
  fall back to `none_recommend_manual` with the raw suggestion logged.
- **Masking before the API.** Obligor names/ids are pseudonymised
  (`Party-XXXXXX`) and monetary amounts bucketed before any context leaves the
  process; a test asserts no raw names appear in the outbound payload.
- **Diagnosis cache lives in its own SQLite file** so it survives demo resets:
  a pre-flight run makes live-demo diagnoses instant, and the cache is the
  automatic fallback if the API drops mid-demo.
- **Late batches are staged, not auto-loaded** — backfill is an explicit,
  gated remediation, mirroring real ops controls.
- **Verification modes per action**: data-mutating actions re-run the
  originating detection rule; task-creating actions verify the task exists;
  pause/suppress verify the state they claim. Reversible actions auto-rollback
  on verification failure and escalate.

## Deviations from the brief (and why)

- **LLM routing by severity.** High/Critical exceptions get the live
  `claude-sonnet-4-6` call; Low/Medium use the *same engine's* deterministic
  path (still BM25-retrieving and citing runbooks) so replay stays fast and
  cheap. Configurable via `llm_min_severity` in `config/detection_rules.yaml`.
- **Drift metric.** Implemented as divergence between the agent's computed
  output and the risk system of record for the same snapshot (rolling history
  is also charted). This makes the drift *causally* produced by the injected
  break and *exactly* recoverable by remediation, rather than a cosmetic
  random walk.
- **rest_api connector transport.** The connector calls the simulated
  CreditMaster service layer in-process; the HTTP endpoint
  (`/source-api/creditmaster/*`) exists and serves identical data, but replay
  ticks don't depend on the server's own HTTP loop.
- **Byte-identical regeneration** is asserted for all CSV/JSON artefacts; the
  two source SQLite files are rebuilt deterministically from the same rows.

## Scaling beyond the prototype (10M+ rows / high-volume agent telemetry)

Swap storage and transport, keep the control plane: **DuckDB or Postgres**
replaces SQLite for the analytics store (the detection rules are plain SQL and
port directly; DuckDB gives columnar scans for the RWA-style aggregations,
Postgres gives concurrency + row-level security). Agent telemetry moves to
**OTLP-native ingestion** (OpenTelemetry collector → Kafka → warehouse), with
the SDK becoming a thin OTel span-attribute convention rather than a bespoke
POST. Detection shifts from replay-tick batch scans to **streaming/incremental
evaluation** (watermark-driven freshness, stateful drift detectors over
windows), with rule results materialised instead of recomputed. The hash chain
moves to an append-only ledger table with periodic notarised checkpoints; the
diagnosis engine is unchanged (it is per-exception, not per-row) but gains a
queue with per-tenant rate limits.

## Roadmap (deliberately not built)

- **Incident management workflow** — assignment, comments, post-mortems,
  linking exceptions into incidents.
- **Alert routing** — severity/domain-based delivery to Teams/Slack/email/pager.
- **Prompt & model version registry** — versioned prompts and model pins per
  agent, with eval gates on version promotion.
- Drag-and-drop dashboard builder (explicitly out of scope).
