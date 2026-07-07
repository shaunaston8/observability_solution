/** Central tooltip copy. One place to keep the language consistent with the
 * business case (four-stage model, RDARR, SR 11-7) across every view. */
export const TIPS = {
  // ---- KPIs (Live Data Health)
  mttd: 'Mean Time To Detect — average hours between a break becoming effective (its business date) and RiskLens raising the exception.',
  mttr: 'Mean Time To Resolve — average hours from detection to verified resolution (the originating detection rule re-ran clean).',
  autoRemediated: 'Exceptions fixed without a human: Low tier executes silently, Medium executes flagged for retrospective review. Every execution is verified and recorded in the hash-chained log.',
  fteHours: 'Simulated capacity release: 1.5 hours of manual investigation avoided per auto-remediation.',
  incidentsReaching: 'Daily packs that published while High/Critical exceptions were still open. The suppress-publication action exists to keep this at zero.',
  openExceptions: 'Exceptions not yet RESOLVED, REJECTED or SUPPRESSED — data breaks and AI-agent degradation combined.',

  // ---- scorecards / RDARR
  scorecards: 'Each domain scores 100 per metric, minus a deduction for every open exception mapped to that metric (low −5 · medium −12 · high −25 · critical −40). Click a card to see the datasets, rules and exceptions behind the number.',
  accuracy: 'Are the values right? Degraded by stale ratings feeding RWA, GL reconciliation breaks, collateral valuation gaps and agent output drift.',
  completeness: 'Is everything there, exactly once? Degraded by orphaned records, duplicate loads and override-rate spikes.',
  timeliness: 'Did data land by its SLA deadline? Degraded by late feeds; tied to the freshness error budget below.',
  adaptability: 'Does the pipeline absorb upstream change safely? Degraded by schema drift (data-contract violations) and timezone inconsistencies.',
  slaTarget: 'The share of business days the dataset must meet its deadline over the rolling window (e.g. 99% of days over 30).',
  budgetBurn: 'Error budget consumed: misses ÷ allowed misses for the window. At 100% the budget is exhausted — every further miss is an outright SLA breach.',

  // ---- exceptions feed / drilldown
  severity: 'Impact classification of the break itself, set by the detection rule. Distinct from the risk tier, which gates the selected remediation action.',
  kind: 'One feed, two sources: data breaks from pipeline rules and AI-agent degradation from telemetry rules — diagnosed by the same engine, governed by the same controls.',
  state: 'Position in the enforced lifecycle: DETECTED → TRIAGED → DIAGNOSED → ACTION_PROPOSED → gate → EXECUTING → VERIFYING → RESOLVED. Failures roll back and escalate. Illegal jumps are impossible in code.',
  tier: 'Risk gating of the selected action in context (config/risk_gating.yaml): Low auto-executes silently · Medium auto-executes, flagged for review · High holds for human approval · Critical is recommend-only, human-initiated.',
  diagnosisSource: 'LIVE LLM = single Anthropic call over masked context, cached by fingerprint for instant re-display and API-outage fallback. RULE-BASED = the same engine’s deterministic path, used below the LLM severity threshold.',
  confidence: 'The engine’s stated confidence in the diagnosis. It feeds the model-confidence dimension of risk gating — lower confidence pushes the action toward human approval.',
  masked: 'Data minimisation before the LLM: obligor names/IDs pseudonymised (Party-XXXXXX) and monetary amounts bucketed before any context left the platform. What was masked is logged as field + method, never raw values.',
  runbook: 'Retrieved by BM25 search over the 18-entry ops runbook corpus (including red herrings). The diagnosis must cite the entry it relied on — that citation is the credibility signal.',
  actionEval: 'Every catalogue action applicable to this break type, with each precondition evaluated against live data state. The AI selects from PERMITTED actions only — an out-of-set choice is rejected, retried once, then dropped to a manual recommendation.',
  riskScore: 'Four dimensions from config/risk_gating.yaml: regulatory materiality, financial materiality (plus an irreversibility penalty), model confidence and data sensitivity. The weighted total maps to the tier — edit the YAML and the gating changes, no code.',
  lineage: 'The blast radius: the source system that fed the broken table, the report that consumes it, and the AI agents that ingested it. This is how a data break is traced into AI degradation.',
  lifecycle: 'Every state transition with actor and timestamp, persisted to the append-only hash-chained log.',

  // ---- agents
  successRate: 'Share of runs ending in success — not failed, escalated or overridden.',
  overrideRate: 'Share of runs where a human overrode the agent’s output. A rising override rate is a leading indicator of eroding trust and raises its own exception when it spikes.',
  costToday: 'Today’s token spend at the agent’s model rates — the FinOps view of the fleet.',
  drift: 'Output drift: divergence between the agent’s computed result and the risk system of record for the same snapshot. Fires above 5% and links back to the upstream data break via lineage.',
  evalPass: 'Pass rate on the agent’s golden test set (20 input → expected cases), runnable on demand — ongoing model performance monitoring in the SR 11-7 sense.',
  calibration: 'Stated confidence vs observed success rate, bucketed. Points below the diagonal mean the agent claims more certainty than its outcomes support — overconfidence raises an exception.',
  guardrails: 'Policy interceptions during runs, e.g. an attempt to include a masked field in generated output. A cluster of violations raises an exception proposing to pause the agent.',
  latency: 'Run latency percentiles from telemetry (p50 = median, p95 = tail).',
  upstreamDeps: 'The tables this agent consumes, self-reported through the SDK on every run. This field is what links agent runs to data lineage — and agent degradation to upstream breaks.',
  outputMetric: 'The agent’s headline output for the run (for rwa-calc-agent: total portfolio RWA). Monitored for drift against the system of record.',
  selfObserved: 'The platform’s own diagnosis engine publishes telemetry through the same SDK and API as every other agent — the observability platform is itself observed.',

  // ---- actions panel
  proposed: 'High tier holds for explicit human approval; Critical is recommend-only and must be human-initiated. Approve executes and verifies; Modify swaps to a different permitted action — never free text.',
  autonomous: 'Low tier executed silently; Medium executed and flagged for retrospective review. Every execution is verified afterwards and rolled back automatically if verification fails.',
  escalated: 'Post-execution verification failed: reversible actions were rolled back automatically, then escalated for manual review. Irreversible actions escalate immediately.',

  // ---- remediation log
  chain: 'Append-only log where each row stores sha256(previous_row_hash + payload). Editing or deleting any historical row breaks verification from that point forward — tamper-evidence for every state change, execution, approval and rollback.',

  // ---- connectors
  syncHealth: 'healthy = last sync clean · degraded = a batch was held for a contract violation · failed = source unreachable · pending = not yet synced.',
  stagedBatches: 'Batches held at the gate instead of loaded: contract violations wait for a governed remap or re-emit; late arrivals wait for the gated backfill action.',
  contracts: 'Versioned schema agreements per dataset — columns, types, nullability, keys and a freshness expectation. Every inbound batch header is validated against the active version; a mismatch is a schema-drift exception.',
  connectorRegistry: 'The only way data enters RiskLens. Three types: file_drop (watches a folder), rest_api (polls a source-system API), database (reads an upstream DB). Each pulls rows by loaded_at watermark.',

  // ---- detection rules
  userRules: 'Rules authored by domain experts from governed templates — never free-form SQL. Category picks the RDARR metric the breach degrades; the template and parameters are validated against live schema. Breaches enter the same exceptions feed, diagnosis and remediation loop as built-in rules.',
  builtinRules: 'The platform’s configured detection rules (config/detection_rules.yaml) covering the eight break types plus the four agent-degradation monitors. Thresholds live in config, not code.',
  provisionedRules: 'Baseline completeness / freshness / uniqueness checks created automatically when a dataset is onboarded through the Add Dataset wizard.',
  dryRun: 'Evaluates the rule against live data right now and shows the breach count and sample records — nothing is saved and no exception is raised. Test before you deploy.',
  ruleCategory: 'The RDARR metric this rule protects. It determines which template types are available and which scorecard metric a breach degrades: accuracy → value range · completeness → null-rate / uniqueness · timeliness → freshness.',
  ruleBreachFlow: 'When a user rule breaches, a user_rule_breach exception is raised, diagnosed (citing runbook RB-019), and remediated by raising a data-quality task with the dataset steward — user-authored rules never auto-mutate data.',

  // ---- new: anomaly / incidents / maker-checker / lineage / what-if
  anomalyMonitors: 'Learned detection: baselines (mean/std per business date) are learned from each dataset’s own history — nobody writes a threshold. A metric deviating beyond the z-score limit raises an anomaly exception, catching what no rule anticipated.',
  incidents: 'Related exceptions are correlated into one incident — linked by lineage (an agent exception tracing to its upstream data break) or by locality (same dataset and business date). One board-legible object instead of scattered alerts.',
  fourEyes: 'Maker-checker control: Critical actions need two approvals from DIFFERENT approvers; a repeat approval by the same person is rejected. Configured in risk_gating.yaml, enforced in the workflow engine, evidenced in the hash-chained log.',
  lineageGraph: 'The blast radius rendered as a graph: source system → broken dataset → downstream datasets → report → consuming AI agents. Broken nodes pulse red; impacted nodes are amber.',
  whatIf: 'Governance simulation: replay every gated action in this session against proposed tier thresholds and see exactly which decisions would have needed more (or less) human oversight. Read-only — apply for real by editing config/risk_gating.yaml.',

  // ---- reports & replay
  scheduledPacks: 'On-demand packs from the button, plus a scheduled-report simulation that stamps a pack into the archive at 17:00 each replay day.',
  savedViews: 'Filter/sort configurations saved per user from the Exceptions Feed. Stored in SQLite — they survive restarts.',
  replay: 'The demo mechanism: data batches and agent telemetry play back in loaded_at order at an adjustable speed. Pause any time — every drilldown works at any simulated moment.',

  // ---- domain drilldown
  domainDatasets: 'The tables mapped to this domain, each with the connector it arrives through, its sync health and its active data contract.',
  domainRules: 'Detection rules evaluated continuously against this domain’s datasets, including checks auto-provisioned at onboarding. Raised/open count the exceptions each rule has produced.',
  domainExceptions: 'Every exception raised in this domain — click one for its diagnosis, action evaluation and lineage.',
}

/** RDARR metric-name → tooltip, for iterating over metric bars. */
export const METRIC_TIPS = {
  accuracy: TIPS.accuracy,
  completeness: TIPS.completeness,
  timeliness: TIPS.timeliness,
  adaptability: TIPS.adaptability,
}
