# RiskLens — Technical Documentation

Audience: a developer new to the codebase who needs to understand how it works
and pick up the build. Read this top to bottom once, then use it as a
reference. Paths are relative to the repo root.

---

## 1. What the app is

RiskLens is a local, two-process web application that demonstrates unified
**data observability** and **AI-agent observability** for a synthetic credit
risk domain:

- A **replay engine** plays back ~12 simulated business days of data batches
  and agent telemetry at adjustable speed.
- As batches land, a **detection engine** raises exceptions (data breaks and
  agent degradation) into one feed.
- A **diagnosis engine** (Anthropic LLM + runbook retrieval, with a
  deterministic fallback) explains each exception and selects a remediation
  action **from a fixed catalogue only**.
- A **workflow engine** drives each exception through an enforced state
  machine, gates the action by risk tier (auto vs human approval), executes
  it, verifies the fix, and rolls back on failure.
- Everything is recorded in an **append-only hash-chained log**.

There is no real infrastructure: "source systems" are local files/SQLite
databases, and the AI agent fleet is simulated (but does real computation
against the data, which is what makes the demo causal — see §11).

## 2. Tech stack and processes

| Process | Tech | Port | Started by |
|---|---|---|---|
| Backend API + replay engine | Python 3.11+ / FastAPI / Uvicorn / SQLite | 8000 | `run.ps1` / `run.sh` → `uvicorn backend.app.main:app` |
| Frontend | React 18 + Vite + Tailwind v4 | 5173 | `npm run dev` in `frontend/` |

The Vite dev server proxies `/api/*` and `/source-api/*` to :8000
(`frontend/vite.config.js`), so the browser only ever talks to :5173.

Inside the backend process there are **three long-lived threads**:

1. **Uvicorn worker(s)** — serve HTTP.
2. **Replay thread** (`backend/replay/engine.py::_loop`) — wakes every 250ms;
   if playing, advances the simulated clock and calls `process(sim_time)`.
3. **Diagnosis worker** (`backend/diagnosis/worker.py`) — a queue consumer so
   LLM calls never block the replay tick. Tests and instant-load set
   `worker.synchronous = True` to run diagnosis inline.

All three share one SQLite connection guarded by a re-entrant lock
(`backend/app/db.py`). SQLite is opened in WAL mode; state survives restarts.

## 3. Repository layout

```
backend/
  app/
    config.py          paths, timeline constants, YAML loaders (mtime-cached), model id
    lineage.py         structured lineage graphs + blast radius for drilldowns
    db.py              SQLite layer: schema DDL, tx(), q()/q1()/scalar(), replay_state kv
    main.py            FastAPI app: every HTTP route + startup bootstrap()
    kpis.py            KPI summary + RDARR domain scorecards
  generators/
    generate_data.py   seeded dataset + the 8 injected breaks + manifest
    contracts.py       v1 data contracts for core datasets
    runbooks.py        the 18-entry ops runbook corpus (RB-001..RB-018)
  connectors/
    base.py            Connector base class, SyncResult, register_connector()
    file_drop.py       CSV folder watcher (+ late-batch staging, remap ingest)
    rest_api.py        polls the simulated CreditMaster API (in-process transport)
    database_conn.py   reads the upstream SQLite database
    registry.py        seeds/loads connectors, sync_all(sim_time)
    contracts.py       contract registry + header validation (schema drift gate)
    onboarding.py      Add-Dataset wizard: schema inference + provisioning
  detection/
    engine.py          rule checkers, raise_exceptions(), verify_exception(), coverage
    sla.py             freshness SLAs + error-budget burn
    user_rules.py      human-authored rules from governed templates (see §9.2a)
    anomaly.py         learned baseline monitors (mean/std per business date,
                       config detection_rules.yaml -> anomaly_monitors; z-score
                       breaches raise `anomaly` exceptions; RB-020)
  workflow/
    incidents.py       incident correlation (union-find over lineage links +
                       shared table/agent + business date; GET /api/incidents)
    state_machine.py   lifecycle states + ALLOWED transition map (guarded)
    chain_log.py       hash-chained remediation log (append/verify)
    preconditions.py   named predicates used by actions.yaml
    actions.py         catalogue evaluation → permitted set; selection preference
    gating.py          risk-tier scoring from config/risk_gating.yaml
    executors.py       the 12 action executors + rollbacks + verification modes
    engine.py          orchestrator: diagnose→propose→gate→execute→verify→rollback
  diagnosis/
    masking.py         pseudonymise names, bucket amounts (pre-LLM)
    retrieval.py       BM25 over runbooks (rank-bm25)
    diagnose.py        LLM call, constrained selection, cache, fallbacks
    worker.py          background diagnosis queue
  agent_telemetry/
    ingest.py          telemetry ingestion service (POST /api/v1/agent-telemetry)
    fleet.py           the simulated agent fleet (real computations, seeded noise)
    metrics.py         fleet metrics, calibration, drift, agent exception detectors
    evals.py           golden-set eval harness (20 cases/agent)
  replay/engine.py     sim clock, process() pipeline, jump/instant/reset
  reports/board_pack.py board-pack HTML export + archive row
  evals/golden/        generated golden eval sets (JSON, idempotent)
  tests/               conftest + 31 acceptance tests
frontend/src/
  api.js               fetch helpers, usePoll hook, formatters, colour maps
  App.jsx              shell: header, nav, view switch
  components/          ReplayBar, ui primitives (Card/Badge/Btn/…)
  views/               HealthView, AgentsView, ExceptionsView, ActionsPanel,
                       RemediationLogView, ConnectorsView, ReportsView
sdk/risklens_agent.py  the agent telemetry SDK (decorator + context manager)
config/                actions.yaml, risk_gating.yaml, detection_rules.yaml,
                       slas.yaml, contracts/*.json
data/                  generated at setup: sources/, file_drop/, holdback/,
                       break_manifest.json, runbooks.json, risklens.db,
                       diagnosis_cache.db, reports/
docs/                  demo_runbook.md, TECHNICAL.md (this file)
```

## 4. Dependencies

### Python (`requirements.txt`)

| Package | Used for | Where |
|---|---|---|
| `fastapi` | HTTP API | `backend/app/main.py` |
| `uvicorn[standard]` | ASGI server | run scripts |
| `pyyaml` | the four config files | `backend/app/config.py` |
| `rank-bm25` | runbook retrieval (BM25Okapi) | `backend/diagnosis/retrieval.py` |
| `anthropic` | LLM diagnosis (Messages API, model `claude-sonnet-4-6`) | `backend/diagnosis/diagnose.py` |
| `httpx` | pulled in for completeness / future HTTP transports (the SDK itself uses stdlib `urllib`) | — |
| `pytest` | test suite | `backend/tests/` |

Standard library carries the rest: `sqlite3` (all storage), `csv`, `json`,
`hashlib` (chain + pseudonyms), `threading`, `random` (seeded generation),
`difflib` (schema-rename similarity), `urllib` (SDK HTTP transport).

### Node (`frontend/package.json`)

| Package | Used for |
|---|---|
| `react`, `react-dom` | UI |
| `vite`, `@vitejs/plugin-react` | dev server/build |
| `tailwindcss`, `@tailwindcss/vite` | styling (Tailwind v4 — no tailwind.config; the plugin + `@import "tailwindcss"` in `src/index.css` is all there is) |
| `recharts` | drift line chart, calibration scatter, daily metric trends |
| `lucide-react` | icons |

### External services

Only the **Anthropic API**, and only when `ANTHROPIC_API_KEY` is set *and* an
exception's severity is at/above `llm_min_severity` (config, default `high`).
Everything else is local.

## 5. The simulated timeline (what the data is)

`backend/generators/generate_data.py` (seed **42**, byte-identical on
regeneration — tested) writes *source-system artefacts*, never the analytics
DB directly:

| Artefact | Serves connector | Contents |
|---|---|---|
| `data/sources/creditmaster.db` | `rest_api` ×2 | `obligors` (2,000), `ratings_history` (~9,000) |
| `data/sources/upstream.db` | `database` ×3 | `facilities` (8,000), `collateral` (5,060), `gl_reconciliation` (5,000) |
| `data/file_drop/exposures_YYYYMMDD.csv` | `file_drop` | 10 daily snapshots × 7,000 rows |
| `data/holdback/limits_covenants.csv` | none (yet) | 3,000 rows, held back for the live onboarding demo |
| `data/break_manifest.json` | — | all 8 injected breaks with record ids and timing |
| `data/runbooks.json` | — | RB-001..RB-018 (incl. agent scenarios + red herrings) |

Every row carries a business date and a **`loaded_at`** timestamp. Connectors
pull rows in the window `(last_sync, sim_time]`, which is how replay ordering
works.

Sim clock runs `2026-06-01T00:00` → `2026-06-13T00:00`
(`config.SIM_START/SIM_END`), business dates `2026-06-01..10`
(`config.BUSINESS_DATES`).

**The 8 injected breaks** (timing = when the batch lands):

| Manifest id | Break | Lands | Auto outcome |
|---|---|---|---|
| BRK-04 | collateral valuation gaps (60 stale/missing) | Jun 2 10:00 | Medium → revaluation task |
| BRK-01 | late feed (bd Jun 3 arrives T+2) | detected Jun 4 09:00 | Low → backfill when batch lands Jun 5 |
| BRK-02 | 40 orphaned exposures (deleted facilities) | Jun 5 06:30 | Medium → quarantine |
| BRK-03 | **rating staleness** — Meridian (OBL-000042) BBB→CCC in history, master stale | Jun 5 07:00 | **High → human approval (golden path)** |
| BRK-05a | 48 GL breaks below materiality | Jun 6 05:00 | High → approval (propose GL adjustment) |
| BRK-05b | 1 GL break of 2.4M above materiality | Jun 7 05:00 | **Critical** (tier floor) → suppress publication |
| BRK-06 | 200 byte-identical duplicate exposures (retry) | Jun 8 06:30 | Low → dedupe |
| BRK-07 | schema drift `drawn_amount`→`drawn_amt` | Jun 9 06:30 | Low → remap under contract |
| BRK-08 | timezone mix (+05:30 vs naive) in ratings batch | Jun 9 07:00 | Low → normalise |

Agent-side exceptions are *not* in the manifest (they are consequences):
rwa-calc drift (Jun 5, from BRK-03), gl-recon override spike +
calibration overconfidence (Jun 6–7), report-narrative guardrail cluster
(Jun 6).

**RWA formula** (must stay consistent between generator, detection, executors
and the fleet): `RWA = EAD × LGD × K(PD)`, `K(PD) = min(12.5·√PD, 12.5)`,
`EAD = drawn + 0.5·undrawn`, PD per rating in
`generate_data.PD_MAP`. All four modules import `PD_MAP`/`k_factor` from the
generator — never re-implement them.

## 6. The tick pipeline (the heart of the app)

`backend/replay/engine.py::process(sim_time)` runs on every clock advance and
is strictly ordered:

```
1. registry.sync_all(sim_time)        connectors pull rows loaded_at ∈ (last_sync, sim]
                                      · header validated against data contract →
                                        violations recorded in staged_batches
                                      · late batches (loaded_at > contract deadline)
                                        staged with reason 'late_arrival', NOT loaded
2. detection.raise_exceptions(sim)    run all rule checkers → candidates →
                                      fingerprint-deduped INSERT into exceptions
                                      → DETECTED → TRIAGED (+ chain log)
3. worker.enqueue(new ids)            diagnosis (async thread; sync in tests/instant)
     └ workflow.engine.process_exception:
         actions.evaluate() → permitted set stored
         diagnose() → root cause + selected_action_id (validated!)
         → DIAGNOSED → propose() → gating.score() →
           Low/Medium: AUTO_APPROVED → execute()
           High/Critical: AWAITING_APPROVAL (human)
4. wf.reevaluate_pending(sim)         exceptions stuck in DIAGNOSED with no
                                      selectable action get their preconditions
                                      re-run — this is how the late-feed backfill
                                      and the drift rerun eventually fire
5. fleet.tick(sim)                    scheduled agent runs whose time passed
                                      (rwa-calc 08:00, gl-recon 09:30,
                                      report-narrative 17:30 — once per sim day)
6. _publication_tick(sim)             daily 17:00: publish "Credit Risk Daily
                                      Pack" (unless held) + stamp a scheduled
                                      board pack into the archive
```

`execute()` (workflow/engine.py) then runs:
`EXECUTING → run executor (undo payload saved first) → VERIFYING → verify per
the action's verification mode → RESOLVED`, or on failure
`→ ROLLBACK (if reversible) → ESCALATED`. Every step appends to the chain log.

Replay controls map to: `play/pause` (flag in `replay_state`), `speed`
(seconds per sim day), `jump` (advance to the next entry in `EVENT_HOURS` and
process once), `instant`/`fast_forward` (step through every event time
synchronously), `reset` (truncate replay-produced tables, keep sources and the
diagnosis cache).

## 7. Database schema (data/risklens.db)

DDL lives in `backend/app/db.py::SCHEMA`. Domain tables mirror the dataset
(§5). Platform tables you will actually touch:

| Table | Purpose | Notes |
|---|---|---|
| `exceptions` | one row per unique break | `fingerprint` UNIQUE is the dedupe key; `detail_json` carries everything diagnosis/preconditions/gating need; `permitted_actions_json`, `diagnosis_json`, `risk_score_json` are snapshots; `auto=1` marks autonomous execution |
| `remediation_log` | hash chain | `hash = sha256(prev_hash + canonical_json(row))`; **never UPDATE/DELETE** |
| `agent_telemetry` | one row per agent run | `output_metric` is the drift signal for rwa-calc; `guardrail_events_json`, `upstream_data_refs_json` |
| `agents` | fleet status | `status` active/paused gates `fleet.tick` and the `agent_currently_active` predicate |
| `connectors` | registry | `last_sync` is the high-water mark; `config_json` holds e.g. `canonical_tz`, `upsert`, `pattern` |
| `staged_batches` | held batches | reason `contract_violation` drives the schema-drift exception; `late_arrival` drives backfill |
| `undo_store` | executor undo payloads | read by rollback procedures |
| `quarantine`, `tasks`, `publications` | executor side-effects | also used by verification modes |
| `replay_state` | key/value | `sim_time`, `playing`, `seconds_per_day`, `fleet_last_run|<agent>`, `last_publication_date` |
| `saved_views`, `scorecard_config`, `reports_archive`, `eval_results`, `contracts_registry`, `provisioned_checks` | UI persistence | |

Separate file: `data/diagnosis_cache.db` — LLM diagnoses keyed by exception
fingerprint. Deliberately **outside** the main DB so `reset` keeps it (instant
re-display in demos, offline fallback).

## 8. Configuration reference (`config/`)

Everything operational is config, not code:

- **`detection_rules.yaml`** — one entry per rule: `rule_id`, `break_type`,
  `table`, `severity`, `params` (thresholds). Also `llm_min_severity` (which
  severities get a live LLM diagnosis). Checker functions are looked up by
  `rule_id` in `detection/engine.py::CHECKERS`.
- **`actions.yaml`** — the remediation catalogue. Each action:
  `action_id`, `applicable_break_types[]`, `preconditions[]` (named predicates
  + params, resolved in `workflow/preconditions.py::PREDICATES`),
  `reversible`, `rollback_procedure`, `risk_dimension_defaults`
  (`data_sensitivity`, `feeds_regulatory_report`), `executor` (name resolved
  in `workflow/executors.py::EXECUTORS`).
- **`risk_gating.yaml`** — tier thresholds (`low_max/medium_max/high_max`),
  per-dimension scoring rules, tier floors, `gl_materiality_threshold`.
  Changing thresholds changes behaviour with zero code changes (tested).
- **`slas.yaml`** — freshness deadlines (`T+lag hh:00`), targets, windows.
- **`contracts/*.json`** — versioned data contracts (schema, types,
  nullability, PK, freshness). Mirrored into `contracts_registry` at startup
  by `connectors/contracts.py::sync_registry()`. The file_drop connector uses
  the contract's `freshness_expectation` to decide a batch is "late".

YAML loaders in `config.py` are deliberately **not cached** so tests (and you)
can edit YAML and see the change on the next call.

## 9. Backend components in detail

### 9.1 Connector framework (`backend/connectors/`)

`Connector.sync(sim_time)` wraps `pull(since, until, result)` per subclass,
updates `last_sync`/`sync_health`, and never raises (failures become
`sync_health='failed'`). Contract-header validation happens inside each
`pull`. `file_drop` additionally:

- peeks the first data row to skip out-of-window files cheaply (batches have a
  uniform `loaded_at`);
- stages contract-violating batches (`staged_batches.reason='contract_violation'`)
  instead of loading them — the schema-drift *exception* is then raised by the
  detection checker that scans `staged_batches`;
- stages late batches (`reason='late_arrival'`) — loaded only by the
  `backfill_late_feed` executor via `FileDropConnector.ingest_with_mapping`.

`onboarding.py` implements the wizard: `infer_schema()` (types via regex,
null profile, distinct ratios, candidate keys, candidate FKs probed against
known masters) → `propose_contract()` → `provision_dataset()` (creates the
table dynamically, registers connector + contract, inserts three
`provisioned_checks` rows, ingests the file). The generic
completeness/uniqueness checks for onboarded datasets run inside
`detection/engine.py::check_provisioned`.

### 9.2 Detection (`backend/detection/engine.py`)

Each checker returns *candidates*:
`{fingerprint, title, detail{records, business_date, financial_amount,
feeds_regulatory_report, ...}}`. The engine adds `break_type/severity/kind/source`
from the rule config. **Fingerprints are the identity of a break** —
`raise_exceptions` inserts only unseen fingerprints, and
`verify_exception` passes when the fingerprint no longer reproduces. Keep them
stable and value-free (e.g. `rating_staleness|OBL-000042`, never include
amounts or timestamps that change tick to tick).

Agent-side candidates come from
`agent_telemetry/metrics.py::detect_agent_exceptions` (drift, calibration
breach, override spike, guardrail cluster), which the engine calls so the feed
is genuinely unified. Drift candidates do a **lineage join**: they look for an
open data exception on any table in the agent's `upstream_data_refs` and
record its fingerprint as `upstream_exception_fingerprint` — that is what the
`upstream_data_break_resolved` precondition later checks.

### 9.2a User-defined rules (`backend/detection/user_rules.py`)

Domain experts author detection rules **from parameterized templates, never
free-form SQL** — the same governed philosophy as the action catalogue.
Category maps to the RDARR metric the breach degrades and constrains the
available templates (`CHECK_TYPES_BY_CATEGORY`): accuracy → `range_check`;
completeness → `null_rate` / `uniqueness`; timeliness → `freshness`.

- `validate()` checks every definition against live schema (dataset exists,
  columns exist, thresholds numeric) *before* any SQL is built — identifiers
  in the generated SQL only ever come from `PRAGMA table_info`, values are
  bound parameters.
- `evaluate()` powers both the dry-run endpoint (`POST /api/rules/test` —
  breach count + sample records, nothing saved) and live detection.
- `check_user_rules()` feeds `detection.engine.current_candidates` with
  `break_type='user_rule_breach'` candidates (fingerprint
  `user_rule_breach|<rule_id>`). The candidate detail carries
  `metric: <category>`, which `kpis.scorecards` uses as an override so the
  breach degrades the author's chosen RDARR metric.
- Remediation: the `raise_data_quality_task` catalogue action (task_created
  verification, gates Low) — user-authored rules route to a data steward and
  never auto-mutate data. Diagnosis cites runbook **RB-019**.
- Storage: `user_rules` table; CRUD + enable/disable via `/api/rules*`;
  builder metadata (datasets/columns/templates) from `/api/rules/meta`.
- UI: the **Detection Rules** view (`RulesView.jsx`) — builder with dry-run,
  plus read-only listings of built-in rules and auto-provisioned checks.

### 9.3 Workflow (`backend/workflow/`)

- `state_machine.py`: states and the `ALLOWED` map. `transition()` looks up
  current state in the DB, raises `IllegalTransition` if the move isn't in the
  map, updates the row, appends to the chain. Human REJECT/SUPPRESS is allowed
  from any non-terminal state. `DIAGNOSED→DIAGNOSED` and
  `ACTION_PROPOSED→ACTION_PROPOSED` self-loops exist for re-evaluation and
  Modify.
- `actions.py::evaluate(exc)`: for each catalogue action whose
  `applicable_break_types` contains the exception's break type, run every
  precondition and record pass/fail + human-readable reason. The UI renders
  this verbatim (the "permitted/blocked with the failed precondition named"
  drilldown). `preferred_permitted()` implements deterministic selection order
  (`PREFERENCE`); for break types with an explicit list it returns `None` when
  none of the preferred actions are permitted — that is what makes the drift
  exception *wait* for the rerun instead of proposing `pause_agent`.
- `gating.py::score(exc, action, cfg=None)`: four dimensions → weighted total
  → tier by thresholds; GL-above-materiality floors to Critical. `simulate()`
  replays every gated action against proposed thresholds (the read-only what-if
  simulator behind `POST /api/gating/simulate`).
- `engine.py::approve()` implements maker-checker: approvals accumulate in
  `exceptions.approvals_json`; `risk_gating.yaml -> approvals` sets how many a
  tier needs (Critical: 2) and `four_eyes: true` rejects repeat approvers.
  Returns `None` while further approvals are pending.
- `executors.py`: every executor saves an undo payload to `undo_store`
  **before** mutating, returns `{before, after}` for the chain log.
  `ACTION_VERIFICATION` maps each action to its verification mode:
  `rule_clear` (re-run originating rule), `task_created`, `publication_held`,
  `agent_paused`.
- `engine.py`: the orchestration described in §6, plus the human endpoints
  `approve/reject/suppress/modify` (Modify only accepts an action from the
  stored permitted set).

### 9.4 Diagnosis (`backend/diagnosis/`)

`diagnose(exc, evaluation)` in order:

1. **Cache lookup** by fingerprint (separate SQLite). A cached selection that
   is no longer permitted is downgraded to `none_recommend_manual`.
2. **Mask** (`masking.py`): obligor names/ids → `Party-<sha1[:6]>`, monetary
   fields → buckets (`"1M-10M"`), record lists truncated to 10. Returns a
   `mask_log` (field + method only — never raw values) that powers the
   "data minimised before LLM" badge.
3. **Retrieve** top-2 runbooks by BM25 over symptom/cause/resolution text.
4. **Route**: severity below `llm_min_severity`, or no API key → the
   deterministic path (`rule_based()`: cite top runbook, select via
   `preferred_permitted`, confidence medium). Otherwise:
5. **LLM call** (`call_llm`): `claude-sonnet-4-6`, structured JSON via
   `output_config.format` whose schema **enums** `selected_action_id` to the
   permitted ids + `none_recommend_manual`. The response is still validated
   (`validate_selection`); an out-of-set/blocked pick is retried once with a
   corrective note, then forced to `none_recommend_manual` with
   `raw_rejected_suggestion` logged. Successful LLM results are cached;
   rule-based results are not (cheap to recompute, and so a later keyed run
   still gets a live diagnosis).
6. Any API exception → rule-based result labelled `rule_based_fallback`.

Both paths run inside `observe_run(...)` from the SDK, so the diagnosis agent
publishes its own telemetry into the platform (`agent_id="diagnosis-agent"`).

`llm_responder` (module global) is the test seam: set it to a callable to
fake API responses without network.

### 9.5 AI observability (`backend/agent_telemetry/`, `sdk/`)

- `sdk/risklens_agent.py`: `observe_run(...)` context manager /
  `@observe_agent(...)` decorator. Builds an OTel-inspired event, times the
  call, marks failures, delivers via `transport` callable or HTTP POST to
  `/api/v1/agent-telemetry`. It must never raise into the observed agent
  (delivery errors are swallowed).
- `fleet.py`: three scheduled agents, seeded per `(agent, date)` so replay is
  deterministic regardless of tick granularity. **`run_rwa_calc` is real**: it
  computes portfolio RWA from `exposures_daily` joined to the *latest* rating
  in `ratings_history` (`compute_portfolio_rwa`). `booked_portfolio_rwa` is
  `SUM(rwa)` — the system of record. The difference between the two is the
  drift signal.
- `metrics.py`: fleet overview tiles, per-agent detail, calibration bins
  (stated confidence vs observed success), `drift_indicator` (latest run vs
  booked baseline + history for the chart), and the four agent exception
  detectors.
- `evals.py`: golden sets under `backend/evals/golden/` (generated once,
  idempotent). The rwa-calc evaluator compares the "agent answer"
  (obligor-master PD — what production booked) against the authoritative
  expectation (latest `ratings_history` rating), which is why its pass rate is
  0.7 while the stale rating is open and 1.0 after the fix. Results insert
  into `eval_results` and feed the fleet view.

### 9.6 API surface (`backend/app/main.py`)

All routes are thin wrappers over the modules above. Groups:
`/api/replay/*`, `/api/scorecards`, `/api/domains/{domain}` (scorecard
drilldown: datasets + rules run + exceptions, built by
`kpis.domain_detail`), `/api/exceptions*` (+ approve/reject/
suppress/modify), `/api/actions/catalogue`, `/api/agents*` (+ evals),
`/api/v1/agent-telemetry` (public ingestion), `/api/remediation-log*`,
`/api/connectors*` (+ infer-schema, onboard), `/api/contracts`,
`/source-api/creditmaster/{table}` (the simulated source system),
`/api/views*`, `/api/scorecard-config`, `/api/reports*`, and meta
(`/api/manifest`, `/api/coverage`, `/api/runbooks`, `/api/tasks`,
`/api/publications`).

`bootstrap()` (lifespan) is idempotent: init schema, generate data if missing,
sync contracts, seed connectors, ensure agents, generate golden sets, default
replay state; then starts the diagnosis worker and replay thread.

## 10. Frontend

Plain React (no router — `App.jsx` switches views; no state library — each
view polls). Conventions:

- **`usePoll(path, ms)`** in `api.js` is the only data-fetching mechanism
  (1–5s intervals). Errors are swallowed so a backend restart doesn't blank
  the UI.
- Shared primitives in `components/ui.jsx` (`Card`, `Badge`, `Btn`, `Stat`);
  colour maps for severity/tier/state in `api.js`.
- **Tooltips**: all hover-help copy lives in one glossary, `src/tooltips.js`
  (`TIPS`, `METRIC_TIPS`) — edit wording there, not inline. The `Tip`
  component in `ui.jsx` renders either an ⓘ icon or wraps its children
  (dotted-underline convention for terms), using a `position: fixed` bubble so
  it escapes scroll/overflow containers and flips above the anchor near the
  bottom of the viewport. `Card` and `Stat` accept a `help` prop that renders
  a `Tip` next to the title/label.
- `ExceptionsView.jsx` exports `ExceptionDetail`, `DiagnosisCard`,
  `ActionEvaluation`, `RiskScore` — reused by `ActionsPanel` and by
  `HealthView`'s domain drilldown (clicking a scorecard opens `DomainDetail`,
  which fetches `/api/domains/{domain}` and links each exception through to
  the full `ExceptionDetail`).
- The drilldown renders backend truth verbatim (precondition reasons, gating
  reasons, transition log) — if you change backend wording, the UI follows.

Build: `npm run build` → `frontend/dist/` (not served by the backend; the demo
uses the dev server).

## 11. Critical elements — read before changing anything

These are the load-bearing walls. Breaking any of them breaks the demo or the
guarantees the demo claims.

1. **The golden-path causal chain.** Meridian (OBL-000042) must be the *only*
   baseline staleness candidate. The generator guarantees every obligor's
   latest `ratings_history` record equals the master (historical records are
   dated 2021–2024, strictly before master rating dates in 2025–26). If you
   touch rating/date generation, re-run the smoke flow and check exactly one
   `rating_staleness` exception exists.
2. **One RWA formula.** `PD_MAP` and `k_factor` in
   `generators/generate_data.py` are imported by detection, executors, fleet
   and evals. A second copy that drifts by a rounding mode will produce
   phantom drift or failed verifications.
3. **Fingerprint stability.** Detection dedupe, diagnosis caching,
   verification, and the drift↔staleness lineage link all key on
   `exceptions.fingerprint`. Never embed volatile values in a fingerprint;
   never change the format of an existing one casually (it invalidates the
   diagnosis cache and the lineage predicate).
4. **State machine legality.** All state changes must go through
   `state_machine.transition()`. Direct `UPDATE exceptions SET state=…` breaks
   both the guard guarantees and the chain-log audit trail. The acceptance
   test asserts illegal moves raise.
5. **Chain log is append-only.** Only `chain_log.append()` writes to
   `remediation_log`. Any UPDATE/DELETE makes `verify()` fail (that's the
   point — there's a test that tampers and expects failure).
6. **Constrained selection.** The LLM's schema enums the permitted ids AND the
   response is re-validated. If you add a new selection path, it must go
   through `validate_selection` — the "AI can't invent a fix" claim is the
   product's central control.
7. **Masking before the API.** Anything added to the LLM payload must go
   through `masking.mask_exception` first.
   `test_12_masking_no_raw_obligor_names_in_outbound_payload` will catch you
   if it doesn't — keep it passing.
8. **Determinism.** Generator: single seeded `random.Random(42)`, fixed float
   formatting, `newline=""` writes, `json.dumps(sort_keys=True)`. Fleet:
   seeded per `(agent, date)`. Hashing: `db.jdump` (sorted keys) everywhere a
   hash is computed. `test_02` hashes two fresh generations against each other
   *and* against the checked-in data — if you intentionally change generated
   data, regenerate `data/` (`python -m backend.generators.generate_data`) so
   the live tree matches.
9. **Gating calibration.** Tiers are arithmetic over
   `risk_gating.yaml` + `actions.yaml` sensitivity defaults + exception
   `financial_amount`. Deliberate choices: `high_max: 10` (so the golden-path
   fix is High, not Critical, at medium confidence); `pause_agent` sensitivity
   `restricted` (so pausing an agent is always High); drift exceptions carry
   `financial_amount: 0` (so the rerun gates Medium and auto-heals). If you
   retune, run `test_15`/`test_16` and re-check the golden path.
10. **Selection preferences.** `workflow/actions.py::PREFERENCE` — for break
    types listed there, *no fallback to "any permitted action"*. Removing that
    behaviour makes the drift exception propose `pause_agent` immediately and
    the self-healing beat disappears.
11. **Threading discipline.** All DB access via `db.q/q1/scalar/tx` (they take
    the lock). Long work on the replay thread delays ticks; anything that can
    call the network belongs on the diagnosis worker.
12. **The diagnosis cache lives in its own DB file** and must survive
    `replay.reset()` — the demo's offline-fallback story depends on it.

## 12. Common tasks (recipes)

**Add a new detection rule / break type**
1. Add a rule entry to `config/detection_rules.yaml`.
2. Write `check_<rule_id>(rule, sim_time)` in `detection/engine.py` returning
   candidates with a stable fingerprint; register in `CHECKERS`.
3. Map the break type to ≥1 action in `config/actions.yaml`
   (`test_17` enforces this) and, if selection order matters, add a
   `PREFERENCE` entry.
4. Add a runbook entry to `generators/runbooks.py` and regenerate data.
5. If it's an injected break, add it to the generator + manifest and update
   `MANIFEST_TYPES` in the tests.

**Add a remediation action**
1. Entry in `config/actions.yaml` (preconditions reference names in
   `preconditions.PREDICATES` — add predicates there).
2. Executor + rollback in `workflow/executors.py`; register in `EXECUTORS`,
   `ROLLBACKS`, and pick a mode in `ACTION_VERIFICATION`.
3. The executor must save an undo payload before mutating.

**Add an agent to the fleet**
1. Add metadata in `agent_telemetry/ingest.py::AGENT_META`.
2. Write a `run_<agent>` function in `fleet.py` using
   `observe_run(..., transport=ingest_event)` with seeded randomness and a
   `run.timestamp` set from sim time; add to `SCHEDULE`.
3. Optional: golden eval set in `evals.py` (`generate_golden_sets` +
   `EVALUATORS`).

**External agent integration (the real-world story)**: import
`sdk/risklens_agent.py`, decorate the agent's entrypoint, point it at
`POST /api/v1/agent-telemetry`. Nothing else is required.

**Add a connector type**: subclass `Connector` in `backend/connectors/`,
implement `pull`, register in `registry.CONNECTOR_TYPES`.

**Change the timeline**: `config.SIM_START/SIM_END/BUSINESS_DATES` + the
generator's hardcoded break dates + `replay.EVENT_HOURS` if you add new
times-of-day. The tests encode several dates — search for `2026-06`.

## 13. Testing and debugging

- `\.venv\Scripts\python -m pytest backend/tests -q` — 24 ordered acceptance
  tests (`test_acceptance.py`). `conftest.py` points `config.DB_PATH` and the
  diagnosis cache at a temp dir and sets the diagnosis worker synchronous, so
  tests never touch `data/risklens.db` and never call the network
  (LLM behaviour is exercised through the `llm_responder` seam).
- Fast manual smoke without the server:
  ```python
  from backend.app.main import bootstrap
  from backend.replay import engine as replay
  bootstrap(); replay.reset(); replay.fast_forward()
  ```
  then query `backend.app.db`.
- Useful inspection endpoints: `/api/coverage` (manifest vs detected),
  `/api/manifest`, `/api/remediation-log/verify`, `/api/replay/state`.
- Logs: exceptions in replay/worker threads print tracebacks to the uvicorn
  console (they are caught so the threads survive).
- To hard-reset a wedged demo DB: stop the backend, delete
  `data/risklens.db*`, restart (bootstrap rebuilds; sources are untouched).
  Delete `data/diagnosis_cache.db` too if you want cold LLM calls.

## 14. Gotchas

- **Time is simulated.** Everything uses `replay_state.sim_time` (ISO string,
  lexicographically comparable). Never use wall-clock in detection, gating,
  executors, or telemetry timestamps (chain-log entries use wall-clock only as
  a fallback when no sim time exists).
- SQLite string comparison does the date math almost everywhere; keep every
  date/timestamp in ISO `YYYY-MM-DD[THH:MM:SS]` format or comparisons silently
  misbehave.
- `INSERT OR REPLACE` is used for master tables (connectors configured with
  `upsert: true`); `exposures_daily` is append-only by design (duplicates must
  be able to exist for BRK-06).
- The rest_api connector talks to the CreditMaster *service layer* in-process;
  the `/source-api/...` HTTP endpoint serves the same function for
  demonstration. Don't "fix" the connector to call HTTP — replay ticks would
  then depend on the server's own event loop.
- Tailwind v4: there is no `tailwind.config.js`; utilities come from the Vite
  plugin. Custom CSS lives in `src/index.css` only.
- The frontend intentionally has no test suite; the backend tests + the build
  are the gate. If you add UI logic more complex than rendering API truth,
  consider adding component tests then.
