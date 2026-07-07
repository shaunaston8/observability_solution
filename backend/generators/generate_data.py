"""Seeded synthetic credit-risk dataset generator (seed=42, byte-identical).

Writes source-system artefacts that the connector framework ingests during
replay -- nothing is loaded directly into the analytics DB:
  data/sources/creditmaster.db  obligors + ratings_history  (rest_api source)
  data/sources/upstream.db      facilities, collateral, gl_reconciliation (database source)
  data/file_drop/*.csv          exposures_daily, one file per business date (file_drop source)
  data/holdback/limits_covenants.csv   held back for the live onboarding demo
  data/break_manifest.json      catalogue of all 8 injected breaks
  data/runbooks.json            ops runbook corpus (incl. agent scenarios + red herrings)
  config/contracts/*.json       v1 data contracts for the core datasets
"""
import csv
import json
import random
import sqlite3
from pathlib import Path

from ..app import config

RATING_LADDER = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC"]
RATING_WEIGHTS = [2, 6, 18, 34, 24, 12, 4]
PD_MAP = {"AAA": 0.0003, "AA": 0.0008, "A": 0.0018, "BBB": 0.004,
          "BB": 0.012, "B": 0.045, "CCC": 0.15}

MERIDIAN_ID = "OBL-000042"
MERIDIAN_NAME = "Meridian Industrial Holdings"
MERIDIAN_FACS = [f"FAC-{n:06d}" for n in range(100, 135)]      # 35 large facilities
ORPHAN_FACS = [f"FAC-{n:06d}" for n in range(90001, 90009)]    # never in facilities master

BASELINE_LOAD = "2026-05-31T18:00:00"

FIRSTS = ["Northgate", "Silverline", "Crestview", "Blackwood", "Harborlight",
          "Ironbridge", "Stonefield", "Vantage", "Copperfield", "Lakeshore",
          "Redmont", "Falcon Ridge", "Greystone", "Windward", "Oakhaven",
          "Summit Peak", "Bluewater", "Kestrel", "Pinnacle", "Ashford",
          "Brightline", "Cobalt", "Danforth", "Eastvale", "Foxglove"]
MIDS = ["Industrial", "Maritime", "Capital", "Agri", "Consumer", "Digital",
        "Energy", "Freight", "Materials", "Retail", "Pharma", "Automotive"]
SUFFIXES = ["Holdings", "Group", "Partners", "Corp", "Industries", "Logistics",
            "Ventures", "Trading"]
INDUSTRIES = ["Industrial Manufacturing", "Shipping & Logistics", "Retail",
              "Energy & Utilities", "Healthcare", "Technology", "Agriculture",
              "Real Estate", "Financial Services", "Telecommunications"]
COUNTRIES = ["GB", "US", "DE", "FR", "NL", "SG", "AU", "CA", "CH", "JP"]
FACILITY_TYPES = ["Revolving Credit", "Term Loan", "Trade Finance",
                  "Overdraft", "Project Finance", "Bridge Loan"]
COLLATERAL_TYPES = ["Commercial Property", "Listed Equities", "Cash Deposit",
                    "Receivables", "Plant & Machinery", "Inventory"]
COVENANT_TYPES = ["LTV Cap", "Interest Coverage", "Net Leverage", "Minimum Liquidity"]


def k_factor(pd: float) -> float:
    """Simplified regulatory capital multiplier: K = min(12.5 * sqrt(PD), 12.5)."""
    return min(12.5 * (pd ** 0.5), 12.5)


def compute_rwa(ead: float, lgd: float, pd: float) -> float:
    """RWA = EAD * LGD * K(PD). Internally consistent so a stale rating
    produces a quantifiably wrong RWA."""
    return ead * lgd * k_factor(pd)


def _f(x: float) -> str:
    return f"{x:.2f}"


def _write_csv(path: Path, header: list[str], rows: list[list]):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def generate(data_dir: Path | None = None, contracts_dir: Path | None = None) -> dict:
    rng = random.Random(config.SEED)
    data_dir = Path(data_dir or config.DATA_DIR)
    contracts_dir = Path(contracts_dir or config.CONTRACTS_DIR)
    sources = data_dir / "sources"
    file_drop = data_dir / "file_drop"
    holdback = data_dir / "holdback"
    for d in (sources, file_drop, holdback, contracts_dir):
        d.mkdir(parents=True, exist_ok=True)

    manifest = {"seed": config.SEED, "breaks": []}

    # ---------------- obligors ----------------
    name_combos = [f"{a} {b} {c}" for a in FIRSTS for b in MIDS for c in SUFFIXES]
    rng.shuffle(name_combos)
    obligors = []
    for i in range(1, 2001):
        oid = f"OBL-{i:06d}"
        rating = rng.choices(RATING_LADDER, weights=RATING_WEIGHTS)[0]
        rd = f"202{rng.choice([5,5,5,6])}-{rng.randint(1,12):02d}-{rng.randint(1,28):02d}"
        row = {
            "obligor_id": oid, "name": name_combos[i - 1],
            "industry": rng.choice(INDUSTRIES), "country": rng.choice(COUNTRIES),
            "internal_rating": rating, "rating_date": rd,
            "pd": PD_MAP[rating], "loaded_at": BASELINE_LOAD,
        }
        if oid == MERIDIAN_ID:
            row.update(name=MERIDIAN_NAME, industry="Industrial Manufacturing",
                       country="GB", internal_rating="BBB",
                       rating_date="2025-11-20", pd=PD_MAP["BBB"])
        obligors.append(row)
    obligor_rating = {o["obligor_id"]: o["internal_rating"] for o in obligors}

    # ---------------- facilities ----------------
    facilities = []
    for i in range(1, 8001):
        fid = f"FAC-{i:06d}"
        if fid in MERIDIAN_FACS:
            oid, limit = MERIDIAN_ID, rng.uniform(60e6, 180e6)
        else:
            oid = f"OBL-{rng.randint(1, 2000):06d}"
            limit = rng.choice([rng.uniform(0.5e6, 5e6), rng.uniform(5e6, 25e6),
                                rng.uniform(25e6, 90e6)])
        facilities.append({
            "facility_id": fid, "obligor_id": oid,
            "facility_type": rng.choice(FACILITY_TYPES),
            "limit_amount": round(limit, 2),
            "currency": rng.choices(["USD", "EUR", "GBP"], weights=[5, 3, 2])[0],
            "origination_date": f"20{rng.randint(19, 25)}-{rng.randint(1,12):02d}-{rng.randint(1,28):02d}",
            "maturity_date": f"20{rng.randint(27, 33)}-{rng.randint(1,12):02d}-{rng.randint(1,28):02d}",
            "loaded_at": BASELINE_LOAD,
        })
    fac_by_id = {f["facility_id"]: f for f in facilities}

    # per-facility stable utilisation and LGD so the portfolio is smooth day to day
    fac_util = {f["facility_id"]: rng.uniform(0.35, 0.8) for f in facilities}
    fac_lgd = {f["facility_id"]: round(rng.uniform(0.25, 0.6), 2) for f in facilities}

    # ---------------- collateral ----------------
    collateral = []
    for i in range(1, 5001):
        fid = f"FAC-{rng.randint(1, 7000):06d}"
        collateral.append({
            "collateral_id": f"COL-{i:06d}", "facility_id": fid,
            "collateral_type": rng.choice(COLLATERAL_TYPES),
            "valuation_amount": round(rng.uniform(0.2e6, 40e6), 2),
            "valuation_date": f"2025-{rng.randint(9,12):02d}-{rng.randint(1,28):02d}"
            if rng.random() < 0.5 else f"2026-{rng.randint(1,5):02d}-{rng.randint(1,28):02d}",
            "loaded_at": BASELINE_LOAD,
        })
    # BREAK 4: collateral valuation gaps - a "correction feed" lands on day 2
    # with 60 valuations far outside the revaluation window (and some missing).
    stale_collateral_ids = []
    for j in range(1, 61):
        cid = f"COL-{9000 + j:06d}"
        stale_collateral_ids.append(cid)
        collateral.append({
            "collateral_id": cid, "facility_id": f"FAC-{rng.randint(1, 7000):06d}",
            "collateral_type": rng.choice(COLLATERAL_TYPES),
            "valuation_amount": round(rng.uniform(0.2e6, 20e6), 2) if j % 6 else None,
            "valuation_date": f"2024-{rng.randint(6,10):02d}-{rng.randint(1,28):02d}",
            "loaded_at": "2026-06-02T10:00:00",
        })
    manifest["breaks"].append({
        "break_id": "BRK-04", "break_type": "collateral_valuation_gap",
        "table": "collateral", "business_date": "2026-06-02",
        "loaded_at": "2026-06-02T10:00:00", "record_ids": stale_collateral_ids,
        "description": "Collateral correction feed carries 60 valuations older than the 18-month revaluation window (10 with missing amounts).",
        "expected_detection_rule": "collateral_valuation_gap",
    })

    # ---------------- ratings_history ----------------
    ratings_history = []
    for o in obligors:
        n = rng.randint(3, 5)
        ladder_idx = RATING_LADDER.index(o["internal_rating"])
        for k in range(n):
            # historical records live strictly BEFORE the master rating_date
            # (2021-2024) so the clean baseline has zero staleness candidates
            year = 2021 + k
            hist_rating = RATING_LADDER[max(0, min(len(RATING_LADDER) - 1,
                                                   ladder_idx + rng.choice([-1, 0, 0, 1])))]
            if k == n - 1:  # most recent history record matches the master
                hist_rating = o["internal_rating"]
                rdate = o["rating_date"]
            else:
                rdate = f"{year}-{rng.randint(1,12):02d}-{rng.randint(1,28):02d}"
            ratings_history.append({
                "obligor_id": o["obligor_id"], "rating": hist_rating,
                "rating_date": rdate, "source_system": "CreditMaster",
                "loaded_at": BASELINE_LOAD,
            })
    # BREAK 3 (golden path): Meridian downgraded BBB -> CCC on 2026-06-04 by
    # CreditWatch; the record lands on day 5 but the obligor master stays stale.
    ratings_history.append({
        "obligor_id": MERIDIAN_ID, "rating": "CCC", "rating_date": "2026-06-04",
        "source_system": "CreditWatch", "loaded_at": "2026-06-05T07:00:00",
    })
    manifest["breaks"].append({
        "break_id": "BRK-03", "break_type": "rating_staleness",
        "table": "obligors", "business_date": "2026-06-04",
        "loaded_at": "2026-06-05T07:00:00", "record_ids": [MERIDIAN_ID],
        "description": f"{MERIDIAN_NAME} downgraded BBB->CCC by CreditWatch on 2026-06-04; obligor master not updated, so a stale BBB PD keeps flowing into RWA.",
        "expected_detection_rule": "rating_staleness",
    })
    # BREAK 8: timezone inconsistency - day 9 affirmation batch mixes
    # offset-tagged datetimes (+05:30) with naive dates in the same batch.
    tz_obligors = []
    for j in range(30):
        oid = f"OBL-{500 + j:06d}"
        if oid == MERIDIAN_ID:
            continue
        tz_obligors.append(oid)
        if j < 12:
            rdate = f"2026-06-08T14:30:00+05:30"
        else:
            rdate = "2026-06-08"
        ratings_history.append({
            "obligor_id": oid, "rating": obligor_rating[oid], "rating_date": rdate,
            "source_system": "CreditMaster", "loaded_at": "2026-06-09T07:00:00",
        })
    manifest["breaks"].append({
        "break_id": "BRK-08", "break_type": "timezone_inconsistency",
        "table": "ratings_history", "business_date": "2026-06-08",
        "loaded_at": "2026-06-09T07:00:00", "record_ids": tz_obligors[:12],
        "description": "Rating affirmation batch mixes IST offset-tagged datetimes with naive dates in rating_date - upstream job ran in the Mumbai region after a failover.",
        "expected_detection_rule": "timezone_inconsistency",
    })

    # ---------------- gl_reconciliation ----------------
    gl_rows = []
    small_break_ids, large_break_ids = [], []
    recon_facs = [f"FAC-{i:06d}" for i in range(1, 501)]
    for di, bd in enumerate(config.BUSINESS_DATES):
        loaded = f"2026-06-{int(bd[-2:]) + 1:02d}T05:00:00"
        for fi, fid in enumerate(recon_facs):
            rid = f"REC-{bd.replace('-', '')}-{fi + 1:04d}"
            base = fac_by_id[fid]["limit_amount"] * fac_util[fid]
            noise = rng.uniform(0, 300)
            gl, risk = base + noise, base
            if bd == "2026-06-05" and fi < 48:
                gl = base + rng.uniform(5000, 200000)          # below materiality
                small_break_ids.append(rid)
            elif bd == "2026-06-06" and fi == 7:
                gl = base + 2400000.0                          # above materiality
                large_break_ids.append(rid)
            gl_rows.append({
                "recon_id": rid, "facility_id": fid,
                "gl_balance": round(gl, 2), "risk_system_balance": round(risk, 2),
                "recon_date": bd, "loaded_at": loaded,
            })
    manifest["breaks"].append({
        "break_id": "BRK-05a", "break_type": "gl_recon_break",
        "table": "gl_reconciliation", "business_date": "2026-06-05",
        "loaded_at": "2026-06-06T05:00:00", "record_ids": small_break_ids,
        "description": "48 GL vs risk-system reconciliation breaks (each below the GL materiality threshold) after a suspense-account posting error.",
        "expected_detection_rule": "gl_recon_break",
    })
    manifest["breaks"].append({
        "break_id": "BRK-05b", "break_type": "gl_recon_break",
        "table": "gl_reconciliation", "business_date": "2026-06-06",
        "loaded_at": "2026-06-07T05:00:00", "record_ids": large_break_ids,
        "description": "Single GL reconciliation break of 2.4M - above the materiality threshold, requiring human-initiated remediation.",
        "expected_detection_rule": "gl_recon_break",
    })

    # ---------------- exposures_daily (file drop, one CSV per business date) ----------------
    header = ["exposure_id", "facility_id", "snapshot_date", "drawn_amount",
              "undrawn_amount", "ead", "lgd", "rwa", "loaded_at"]
    exp_files = []
    dup_ids, orphan_ids = [], []
    for bd in config.BUSINESS_DATES:
        day = int(bd[-2:])
        loaded = f"2026-06-{day + 1:02d}T06:30:00"
        if bd == "2026-06-03":
            loaded = "2026-06-05T06:30:00"   # BREAK 1: late-arriving feed (T+2)
        rows = []
        for i in range(1, 7001):
            fid = f"FAC-{i:06d}"
            fac = fac_by_id[fid]
            util = min(0.95, max(0.05, fac_util[fid] + rng.uniform(-0.02, 0.02)))
            drawn = fac["limit_amount"] * util
            undrawn = fac["limit_amount"] - drawn
            ead = drawn + 0.5 * undrawn
            lgd = fac_lgd[fid]
            pd = PD_MAP[obligor_rating[fac["obligor_id"]]]
            rows.append([f"EXP-{bd.replace('-', '')}-{i:06d}", fid, bd,
                         _f(drawn), _f(undrawn), _f(ead), f"{lgd:.2f}",
                         _f(compute_rwa(ead, lgd, pd)), loaded])
        if bd == "2026-06-04":
            # BREAK 2: orphaned exposures referencing deleted facilities
            for j, ofid in enumerate(ORPHAN_FACS):
                for k in range(5):
                    eid = f"EXP-{bd.replace('-', '')}-9{j:01d}{k:04d}"
                    orphan_ids.append(eid)
                    drawn = rng.uniform(1e6, 8e6)
                    ead = drawn * 1.1
                    rows.append([eid, ofid, bd, _f(drawn), _f(drawn * 0.2),
                                 _f(ead), "0.45", _f(compute_rwa(ead, 0.45, 0.012)),
                                 loaded])
        if bd == "2026-06-07":
            # BREAK 6: source-system retry duplicates 200 rows byte-identically
            dup_rows = [rows[idx] for idx in sorted(rng.sample(range(7000), 200))]
            dup_ids = [r[0] for r in dup_rows]
            rows.extend(dup_rows)
        file_header = header
        if bd == "2026-06-08":
            # BREAK 7: schema drift - source renames drawn_amount -> drawn_amt
            file_header = [c if c != "drawn_amount" else "drawn_amt" for c in header]
        fname = f"exposures_{bd.replace('-', '')}.csv"
        _write_csv(file_drop / fname, file_header, rows)
        exp_files.append(fname)

    manifest["breaks"].append({
        "break_id": "BRK-01", "break_type": "late_feed",
        "table": "exposures_daily", "business_date": "2026-06-03",
        "loaded_at": "2026-06-05T06:30:00", "record_ids": ["exposures_20260603.csv"],
        "description": "Exposures snapshot for 2026-06-03 arrives T+2 instead of T+1 09:00 - upstream batch scheduler stalled on a dependency.",
        "expected_detection_rule": "freshness_exposures",
    })
    manifest["breaks"].append({
        "break_id": "BRK-02", "break_type": "orphaned_exposure",
        "table": "exposures_daily", "business_date": "2026-06-04",
        "loaded_at": "2026-06-05T06:30:00", "record_ids": orphan_ids,
        "description": "40 exposure rows reference facilities deleted from the facilities master (decommissioned book migration).",
        "expected_detection_rule": "orphaned_exposures",
    })
    manifest["breaks"].append({
        "break_id": "BRK-06", "break_type": "duplicate_exposures",
        "table": "exposures_daily", "business_date": "2026-06-07",
        "loaded_at": "2026-06-08T06:30:00", "record_ids": dup_ids,
        "description": "Source-system retry re-sent 200 exposure rows byte-identically after a timeout, creating duplicates.",
        "expected_detection_rule": "duplicate_exposures",
    })
    manifest["breaks"].append({
        "break_id": "BRK-07", "break_type": "schema_drift",
        "table": "exposures_daily", "business_date": "2026-06-08",
        "loaded_at": "2026-06-09T06:30:00", "record_ids": ["exposures_20260608.csv"],
        "description": "Source system renamed drawn_amount -> drawn_amt mid-timeline; batch violates data contract exposures_daily v1.",
        "expected_detection_rule": "schema_drift_contract",
    })

    # ---------------- limits_covenants (held back for onboarding demo) ----------------
    cov_rows = []
    for i in range(1, 3001):
        fid = f"FAC-{rng.randint(1, 7000):06d}"
        ctype = rng.choice(COVENANT_TYPES)
        threshold = round(rng.uniform(1.5, 6.0), 2)
        current = round(threshold * rng.uniform(0.6, 1.15), 2)
        cov_rows.append([f"COV-{i:06d}", fid, ctype, f"{threshold:.2f}",
                         f"{current:.2f}", f"2026-0{rng.randint(1,6)}-{rng.randint(1,28):02d}",
                         "BREACH" if current > threshold and ctype != "Interest Coverage" else "OK",
                         "2026-06-10T12:00:00"])
    _write_csv(holdback / "limits_covenants.csv",
               ["covenant_id", "facility_id", "covenant_type", "threshold_value",
                "current_value", "review_date", "status", "loaded_at"], cov_rows)

    # ---------------- source databases ----------------
    for p in (sources / "creditmaster.db", sources / "upstream.db"):
        if p.exists():
            p.unlink()
    cm = sqlite3.connect(sources / "creditmaster.db")
    cm.execute("CREATE TABLE obligors(obligor_id TEXT, name TEXT, industry TEXT, country TEXT, internal_rating TEXT, rating_date TEXT, pd REAL, loaded_at TEXT)")
    cm.execute("CREATE TABLE ratings_history(obligor_id TEXT, rating TEXT, rating_date TEXT, source_system TEXT, loaded_at TEXT)")
    cm.executemany("INSERT INTO obligors VALUES(?,?,?,?,?,?,?,?)",
                   [(o["obligor_id"], o["name"], o["industry"], o["country"],
                     o["internal_rating"], o["rating_date"], o["pd"], o["loaded_at"])
                    for o in obligors])
    cm.executemany("INSERT INTO ratings_history VALUES(?,?,?,?,?)",
                   [(r["obligor_id"], r["rating"], r["rating_date"],
                     r["source_system"], r["loaded_at"]) for r in ratings_history])
    cm.commit(); cm.close()

    up = sqlite3.connect(sources / "upstream.db")
    up.execute("CREATE TABLE facilities(facility_id TEXT, obligor_id TEXT, facility_type TEXT, limit_amount REAL, currency TEXT, origination_date TEXT, maturity_date TEXT, loaded_at TEXT)")
    up.execute("CREATE TABLE collateral(collateral_id TEXT, facility_id TEXT, collateral_type TEXT, valuation_amount REAL, valuation_date TEXT, loaded_at TEXT)")
    up.execute("CREATE TABLE gl_reconciliation(recon_id TEXT, facility_id TEXT, gl_balance REAL, risk_system_balance REAL, recon_date TEXT, loaded_at TEXT)")
    up.executemany("INSERT INTO facilities VALUES(?,?,?,?,?,?,?,?)",
                   [(f["facility_id"], f["obligor_id"], f["facility_type"],
                     f["limit_amount"], f["currency"], f["origination_date"],
                     f["maturity_date"], f["loaded_at"]) for f in facilities])
    up.executemany("INSERT INTO collateral VALUES(?,?,?,?,?,?)",
                   [(c["collateral_id"], c["facility_id"], c["collateral_type"],
                     c["valuation_amount"], c["valuation_date"], c["loaded_at"])
                    for c in collateral])
    up.executemany("INSERT INTO gl_reconciliation VALUES(?,?,?,?,?,?)",
                   [(g["recon_id"], g["facility_id"], g["gl_balance"],
                     g["risk_system_balance"], g["recon_date"], g["loaded_at"])
                    for g in gl_rows])
    up.commit(); up.close()

    # ---------------- data contracts (v1) ----------------
    from . import contracts as contract_defs
    contract_defs.write_core_contracts(contracts_dir)

    # ---------------- manifest + runbooks ----------------
    manifest["breaks"].sort(key=lambda b: b["break_id"])
    with open(data_dir / "break_manifest.json", "w", newline="", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.write("\n")

    from .runbooks import RUNBOOKS
    with open(data_dir / "runbooks.json", "w", newline="", encoding="utf-8") as fh:
        json.dump(RUNBOOKS, fh, indent=2, sort_keys=True)
        fh.write("\n")

    return manifest


if __name__ == "__main__":
    m = generate()
    print(f"Generated dataset with {len(m['breaks'])} injected breaks (seed={config.SEED}).")
