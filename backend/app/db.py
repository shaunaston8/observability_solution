"""SQLite access layer. One shared connection guarded by a re-entrant lock:
the replay thread, diagnosis worker and API handlers all touch the same DB.
File-based so state survives restarts."""
import json
import sqlite3
import threading
from contextlib import contextmanager

from . import config

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def get_conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            _conn = _connect()
        return _conn


@contextmanager
def tx():
    """Serialised write transaction."""
    with _lock:
        conn = get_conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def q(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        cur = get_conn().execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def q1(sql: str, params: tuple = ()) -> dict | None:
    rows = q(sql, params)
    return rows[0] if rows else None


def scalar(sql: str, params: tuple = ()):
    with _lock:
        row = get_conn().execute(sql, params).fetchone()
        return row[0] if row else None


SCHEMA = """
CREATE TABLE IF NOT EXISTS obligors(
  obligor_id TEXT PRIMARY KEY, name TEXT, industry TEXT, country TEXT,
  internal_rating TEXT, rating_date TEXT, pd REAL, loaded_at TEXT);
CREATE TABLE IF NOT EXISTS facilities(
  facility_id TEXT PRIMARY KEY, obligor_id TEXT, facility_type TEXT,
  limit_amount REAL, currency TEXT, origination_date TEXT, maturity_date TEXT, loaded_at TEXT);
CREATE TABLE IF NOT EXISTS exposures_daily(
  exposure_id TEXT, facility_id TEXT, snapshot_date TEXT, drawn_amount REAL,
  undrawn_amount REAL, ead REAL, lgd REAL, rwa REAL, loaded_at TEXT);
CREATE INDEX IF NOT EXISTS ix_exp_snap ON exposures_daily(snapshot_date);
CREATE INDEX IF NOT EXISTS ix_exp_fac ON exposures_daily(facility_id);
CREATE TABLE IF NOT EXISTS collateral(
  collateral_id TEXT PRIMARY KEY, facility_id TEXT, collateral_type TEXT,
  valuation_amount REAL, valuation_date TEXT, loaded_at TEXT);
CREATE TABLE IF NOT EXISTS ratings_history(
  obligor_id TEXT, rating TEXT, rating_date TEXT, source_system TEXT, loaded_at TEXT);
CREATE TABLE IF NOT EXISTS gl_reconciliation(
  recon_id TEXT PRIMARY KEY, facility_id TEXT, gl_balance REAL,
  risk_system_balance REAL, recon_date TEXT, loaded_at TEXT);
CREATE TABLE IF NOT EXISTS limits_covenants(
  covenant_id TEXT PRIMARY KEY, facility_id TEXT, covenant_type TEXT,
  threshold_value REAL, current_value REAL, review_date TEXT, status TEXT, loaded_at TEXT);

CREATE TABLE IF NOT EXISTS connectors(
  connector_id TEXT PRIMARY KEY, name TEXT, type TEXT, source TEXT,
  target_domain TEXT, target_table TEXT, schedule TEXT, last_sync TEXT,
  sync_health TEXT, config_json TEXT, created_at TEXT);

CREATE TABLE IF NOT EXISTS exceptions(
  exception_id TEXT PRIMARY KEY, kind TEXT, break_type TEXT, severity TEXT,
  source TEXT, title TEXT, detail_json TEXT, state TEXT,
  fingerprint TEXT UNIQUE, created_at TEXT, updated_at TEXT,
  detected_at TEXT, resolved_at TEXT,
  diagnosis_json TEXT, permitted_actions_json TEXT,
  selected_action TEXT, risk_tier TEXT, risk_score_json TEXT,
  approver TEXT, auto INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS remediation_log(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, event_type TEXT,
  exception_id TEXT, actor TEXT, payload_json TEXT, prev_hash TEXT, hash TEXT);

CREATE TABLE IF NOT EXISTS agent_telemetry(
  event_id TEXT PRIMARY KEY, agent_id TEXT, agent_name TEXT, agent_version TEXT,
  model TEXT, task_type TEXT, run_id TEXT, timestamp TEXT, latency_ms INTEGER,
  input_tokens INTEGER, output_tokens INTEGER, cost_estimate REAL,
  confidence REAL, outcome TEXT, human_override INTEGER,
  guardrail_events_json TEXT, upstream_data_refs_json TEXT, error TEXT,
  output_metric REAL);
CREATE INDEX IF NOT EXISTS ix_tel_agent ON agent_telemetry(agent_id, timestamp);

CREATE TABLE IF NOT EXISTS agents(
  agent_id TEXT PRIMARY KEY, agent_name TEXT, status TEXT, description TEXT);

CREATE TABLE IF NOT EXISTS diagnosis_cache(
  fingerprint TEXT PRIMARY KEY, response_json TEXT, created_at TEXT, source TEXT);

CREATE TABLE IF NOT EXISTS saved_views(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT, view TEXT, name TEXT,
  config_json TEXT, created_at TEXT, UNIQUE(user, view, name));

CREATE TABLE IF NOT EXISTS scorecard_config(
  user TEXT PRIMARY KEY, config_json TEXT);

CREATE TABLE IF NOT EXISTS quarantine(
  id INTEGER PRIMARY KEY AUTOINCREMENT, table_name TEXT, record_json TEXT,
  exception_id TEXT, ts TEXT, restored INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS tasks(
  task_id INTEGER PRIMARY KEY AUTOINCREMENT, task_type TEXT, detail TEXT,
  exception_id TEXT, status TEXT, created_at TEXT);

CREATE TABLE IF NOT EXISTS publications(
  id INTEGER PRIMARY KEY AUTOINCREMENT, report_name TEXT, business_date TEXT,
  published_at TEXT, status TEXT, had_open_high_exceptions INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS reports_archive(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, filename TEXT,
  created_at TEXT, sim_time TEXT, scheduled INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS eval_results(
  id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT, run_at TEXT,
  pass_rate REAL, results_json TEXT);

CREATE TABLE IF NOT EXISTS replay_state(key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS staged_batches(
  id INTEGER PRIMARY KEY AUTOINCREMENT, connector_id TEXT, batch_ref TEXT,
  reason TEXT, header_json TEXT, ingested INTEGER DEFAULT 0, created_at TEXT);

CREATE TABLE IF NOT EXISTS undo_store(
  id INTEGER PRIMARY KEY AUTOINCREMENT, exception_id TEXT, action_id TEXT,
  payload_json TEXT, ts TEXT);

CREATE TABLE IF NOT EXISTS contracts_registry(
  dataset TEXT, version INTEGER, contract_json TEXT, created_at TEXT,
  PRIMARY KEY(dataset, version));

CREATE TABLE IF NOT EXISTS provisioned_checks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, dataset TEXT, check_type TEXT,
  params_json TEXT, created_at TEXT);

CREATE TABLE IF NOT EXISTS user_rules(
  rule_id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, dataset TEXT,
  category TEXT, check_type TEXT, params_json TEXT, severity TEXT,
  enabled INTEGER DEFAULT 1, created_by TEXT, created_at TEXT);
"""


def init_db():
    with tx() as conn:
        conn.executescript(SCHEMA)
        # additive migrations for DBs created before these columns existed
        try:
            conn.execute("ALTER TABLE exceptions ADD COLUMN approvals_json TEXT")
        except sqlite3.OperationalError:
            pass  # column already present


def state_get(key: str, default=None):
    row = q1("SELECT value FROM replay_state WHERE key=?", (key,))
    return row["value"] if row else default


def state_set(key: str, value):
    with tx() as conn:
        conn.execute(
            "INSERT INTO replay_state(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )


def jdump(obj) -> str:
    return json.dumps(obj, sort_keys=True, default=str)


def jload(s, default=None):
    if not s:
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default
