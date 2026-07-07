"""Central paths and config loading for RiskLens."""
import functools
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
CONTRACTS_DIR = CONFIG_DIR / "contracts"
DATA_DIR = ROOT / "data"
SOURCES_DIR = DATA_DIR / "sources"
FILE_DROP_DIR = DATA_DIR / "file_drop"
HOLDBACK_DIR = DATA_DIR / "holdback"
REPORTS_DIR = DATA_DIR / "reports"
EVALS_DIR = ROOT / "backend" / "evals" / "golden"

DB_PATH = DATA_DIR / "risklens.db"
UPSTREAM_DB_PATH = SOURCES_DIR / "upstream.db"
CREDITMASTER_DB_PATH = SOURCES_DIR / "creditmaster.db"
BREAK_MANIFEST_PATH = DATA_DIR / "break_manifest.json"
RUNBOOKS_PATH = DATA_DIR / "runbooks.json"

SEED = 42
SIM_START = "2026-06-01T00:00:00"
SIM_END = "2026-06-13T00:00:00"
BUSINESS_DATES = [f"2026-06-{d:02d}" for d in range(1, 11)]  # 10 business dates

ANTHROPIC_MODEL = "claude-sonnet-4-6"

for d in (DATA_DIR, SOURCES_DIR, FILE_DROP_DIR, HOLDBACK_DIR, REPORTS_DIR, CONTRACTS_DIR):
    d.mkdir(parents=True, exist_ok=True)


_yaml_cache: dict = {}


def _load_yaml(name: str):
    """Content-hash cache: parsed once per file version, so hot paths don't
    re-parse YAML every tick, while edits (including by tests) are picked up
    immediately on the next call. Keyed on the file bytes, not mtime -
    Windows mtime granularity can miss a write-then-restore within the same
    tick, which would poison the cache."""
    import hashlib
    path = CONFIG_DIR / name
    raw = path.read_bytes()
    digest = hashlib.sha1(raw).digest()
    hit = _yaml_cache.get(name)
    if hit and hit[0] == digest:
        return hit[1]
    data = yaml.safe_load(raw.decode("utf-8"))
    _yaml_cache[name] = (digest, data)
    return data


# Callers must treat loaded config as read-only (the cache returns a shared object).
def load_gating_config():
    return _load_yaml("risk_gating.yaml")


def load_actions_config():
    return _load_yaml("actions.yaml")


def load_detection_config():
    return _load_yaml("detection_rules.yaml")


def load_sla_config():
    return _load_yaml("slas.yaml")


def anthropic_api_key():
    return os.environ.get("ANTHROPIC_API_KEY")
