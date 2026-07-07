# RiskLens — Productionization Plan

What remains between this proof of concept and a production deployment in a
regulated bank. The prototype was built demo-first by design; this document is
the honest gap list, organised by area with a suggested phasing at the end.

Legend: **P1** = blocks any production pilot · **P2** = required for a
regulated go-live · **P3** = maturity/scale.

---

## 1. Architecture & storage

| P | Item | Detail |
|---|---|---|
| P1 | Replace SQLite with Postgres (control plane) + DuckDB/warehouse (analytics) | SQLite's single-writer lock is the core scalability constraint. Detection rules are plain SQL and port directly. Introduce a migration tool (Alembic) — the current `CREATE TABLE IF NOT EXISTS` + try/ALTER approach doesn't version schemas. |
| P1 | Separate the replay engine from the product | The simulated clock, seeded fleet and injected breaks are demo scaffolding. Production needs a scheduler (Airflow/Dagster/cron) driving connector syncs and detection on real time, with the replay engine kept only as a test harness. |
| P1 | Job/queue infrastructure | The in-process diagnosis worker thread becomes a real queue (Celery/RQ/Temporal) with retries, dead-lettering, idempotency keys and per-tenant rate limits. |
| P2 | Horizontal scale & HA | Stateless API pods behind a load balancer; move all state (including `replay_state`-style flags) into the database; health/readiness probes. |
| P2 | Streaming ingestion | Watermark-driven freshness and incremental detection (Kafka/OTLP collector) instead of per-tick full-table scans; materialise rule results rather than recomputing. |
| P3 | Multi-tenancy | Workspace isolation for multiple domains/desks: row-level security, per-tenant config, per-tenant LLM budgets. |

## 2. Security & access control

| P | Item | Detail |
|---|---|---|
| P1 | Authentication | There is none. Integrate SSO (OIDC/SAML against the bank's IdP). Every API route today is anonymous; the `user=demo` query params must become authenticated identity. |
| P1 | Authorization / RBAC | Roles at minimum: viewer, data steward (rules, tasks), approver (High), senior approver (Critical four-eyes), platform admin (config). Enforce server-side per route; the approver name must come from the session, not a text box. |
| P1 | Secrets management | `ANTHROPIC_API_KEY` from a vault (HashiCorp/cloud KMS), not environment variables; connector credentials (real source systems) likewise. |
| P2 | Transport & data at rest | TLS everywhere, encrypted DB volumes, signed board-pack artifacts. |
| P2 | Input hardening | The rule-builder validates against live schema, but a production surface needs rate limiting, payload size caps, CSRF protection, and an allow-list on report file serving. |
| P2 | Audit of reads | The hash chain covers writes; regulated deployments also need access logging (who viewed which exception/report). |

## 3. Connectors & data

| P | Item | Detail |
|---|---|---|
| P1 | Real connector implementations | JDBC/ODBC sources, SFTP/object-store file drops, authenticated REST with paging/backoff; incremental cursors beyond the naive `loaded_at` watermark (CDC where available). |
| P1 | Contract lifecycle management | Contracts today are versioned JSON written by the wizard. Production needs review/approval on contract changes, deprecation windows, and consumer notification. |
| P2 | Data volume strategy | Partitioning/retention for snapshot tables; archival policy; backfill tooling beyond the single-file staged batch. |
| P2 | Reconciliation of the platform itself | Row-count/control-total checks proving RiskLens ingested exactly what sources emitted (observer must be provably faithful). |
| P3 | Interop | Import dbt tests / Great Expectations suites as detection rules; publish OpenLineage events. |

## 4. Detection & remediation engine

| P | Item | Detail |
|---|---|---|
| P1 | Idempotent, transactional executors | Executors mutate data and store undo payloads, but there is no two-phase safety if the process dies mid-execution. Wrap execute+verify in transactions/sagas; make all executors safely re-runnable. |
| P1 | Concurrency control | One exception could be approved twice from two browsers (last-write wins today). Add optimistic locking on state transitions. |
| P2 | Rule/monitor performance | Anomaly monitors and rules re-scan full tables per tick; move to incremental evaluation on new partitions only, with rule-level scheduling and cost budgets. |
| P2 | Anomaly model upgrade | Rolling mean/std with a variance floor is deliberately simple. Production: seasonality-aware baselines (weekday effects, month-end), robust statistics (median/MAD), and per-monitor sensitivity tuning with feedback ("not an anomaly" learning). |
| P2 | Suppression & maintenance windows | Planned-change windows so a known migration doesn't fire fifty exceptions; snooze with expiry; per-rule mute with audit. |
| P3 | Cross-exception orchestration | The upstream-dependency precondition is one hardcoded pattern; generalise to a dependency graph between exceptions with scheduled re-evaluation. |

## 5. Diagnosis & LLM

| P | Item | Detail |
|---|---|---|
| P1 | Prompt/model version registry | Pin prompts + model IDs per engine version; changes go through eval gates before promotion (this is SR 11-7 model change management — currently a README roadmap item). |
| P1 | LLM budget & rate controls | Per-day token/cost budgets, circuit breakers on API errors, and queue back-pressure so an exception storm cannot produce an unbounded bill. |
| P2 | Masking hardening | Current masking pseudonymises known fields; production needs NER-based scanning of *all* outbound text (names can hide in titles/free text), a deny-list audit test per release, and DLP review. |
| P2 | Diagnosis quality telemetry | Capture reviewer feedback (accept/reject/edit) per diagnosis; track citation accuracy; alert on quality regression — the diagnosis agent should have its own eval gate like every other agent. |
| P2 | Runbook corpus management | Runbooks become a governed knowledge base with ownership, review dates and versioning; retrieval upgraded (hybrid BM25 + embeddings) once the corpus outgrows ~100 entries. |
| P3 | On-prem/model-choice flexibility | Abstract the LLM client so regulated deployments can route to approved internal endpoints (Bedrock/Vertex/on-prem) per data-residency policy. |

## 6. AI observability (fleet)

| P | Item | Detail |
|---|---|---|
| P1 | Real SDK hardening | Async/buffered transport with local spooling on outage, schema versioning of the event, clock discipline (server-assigned timestamps), and delivery auth (agents must authenticate to the ingest API). |
| P2 | OTLP alignment | Re-express the event as OpenTelemetry span conventions so agents instrumented with standard OTel SDKs flow in via a collector. |
| P2 | Input drift (PSI) | Monitor input distributions per agent, not just outputs, to catch degradation earlier. |
| P2 | Eval governance | Golden sets under version control with owners and review cadence; eval runs on schedule (not only on demand); promotion gates tied to eval pass rates. |
| P3 | Trace-level capture | Full (masked) prompt/response traces per run with retention policy — the LangSmith-style drilldown. |

## 7. Governance & compliance

| P | Item | Detail |
|---|---|---|
| P1 | Identity-bound approvals | Four-eyes exists, but approver identity must come from SSO, with role checks (senior-approver for Critical) and delegation/absence handling. |
| P2 | Evidence pack export | Regulator-facing bundle per exception/period: chain extract, approvals, verification results, masked diagnosis — the audit-grade sibling of the board pack. |
| P2 | Config change governance | `actions.yaml` / `risk_gating.yaml` / rules changes need PR-style review, environment promotion (dev→UAT→prod), and the what-if simulator run as a required check. |
| P2 | Model risk register | Inventory view of every agent: owner, purpose, risk classification, last validation, eval history (EU AI Act / SR 11-7 alignment). |
| P2 | Retention & legal hold | Defined retention for telemetry, exceptions, chain log and reports; WORM storage or periodic notarised checkpoints for the hash chain. |
| P3 | Incident management workflow | Assignment, comments, postmortems on incidents; alert routing to Teams/Slack/pager (currently roadmap). |

## 8. Operations & quality

| P | Item | Detail |
|---|---|---|
| P1 | Observability of RiskLens itself | Structured logging, metrics (Prometheus), tracing, alerting on worker-queue depth, sync failures, LLM error rates. The watcher must be watched. |
| P1 | CI/CD | Pipeline running the 31 acceptance tests + frontend build + lint on every change; environment configs; versioned releases. |
| P2 | Backup/restore & DR | DB backups with tested restore; RPO/RTO targets; chain-log integrity check as part of restore verification. |
| P2 | Load & soak testing | Sustained ingestion at target volume (10M+ rows/day, thousands of agent runs) with detection latency SLOs. |
| P2 | Frontend hardening | Error boundaries, accessibility pass (keyboard/screen-reader), component tests for the approval and rule-builder flows, code-splitting the 600KB bundle, production build served behind the same auth. |
| P3 | Packaging | Containerisation (Docker/Helm), infrastructure-as-code, and a documented on-prem install path. |

---

## Suggested phasing

**Phase 1 — Pilot-ready (≈6–8 weeks):** SSO + RBAC, Postgres migration + Alembic,
real scheduler replacing the replay clock, queue-based diagnosis worker with LLM
budgets, transactional/idempotent executors with locking, secrets management,
one real connector against a UAT source, CI running the test suite, platform
logging/metrics.

**Phase 2 — Regulated go-live (≈8–12 weeks):** identity-bound four-eyes with
roles, config change governance + what-if as a required check, evidence-pack
export, masking hardening + DLP review, prompt/model registry with eval gates,
retention/WORM for the chain, streaming/incremental detection, backup/DR,
load testing, frontend hardening.

**Phase 3 — Scale & maturity:** multi-tenancy, OTLP-native fleet ingestion,
seasonal anomaly models with feedback learning, trace-level agent capture,
incident management + alert routing, dbt/GX/OpenLineage interop, model risk
register, containerised distribution.

**Explicitly keep from the prototype:** the enumerated action catalogue with
runtime preconditions, the risk-gating matrix as config, the hash-chained log,
masking-before-LLM, the SDK's one-decorator contract, the eval harness, and
byte-identical seeded test data as the regression fixture — these are the
product's differentiators, not demo scaffolding.
