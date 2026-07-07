"""Lightweight eval harness: a golden test set (~20 cases per agent),
runnable on demand from the UI ("Run evals"). Pass rates feed the agent
health view - ongoing model performance monitoring in the SR 11-7 sense.

rwa-calc-agent's evals compare the agent's answer (obligor-master PD, as the
production calc uses) against the authoritative expectation (latest rating in
ratings_history): while the golden-path stale rating is open the Meridian
cases fail, and after remediation the pass rate goes green."""
import json
import random

from ..app import config, db
from ..generators.generate_data import PD_MAP, k_factor
from ..diagnosis import retrieval

GOLDEN_DIR = config.EVALS_DIR


def _write(name: str, cases: list[dict]):
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    path = GOLDEN_DIR / f"{name}.json"
    if not path.exists():
        with open(path, "w", newline="", encoding="utf-8") as fh:
            json.dump(cases, fh, indent=2, sort_keys=True)
            fh.write("\n")


def generate_golden_sets():
    rng = random.Random(config.SEED)
    # rwa-calc-agent: 6 Meridian facilities + 14 others
    rwa_cases = []
    facs = [f"FAC-{n:06d}" for n in range(100, 106)] + \
           [f"FAC-{rng.randint(200, 6999):06d}" for _ in range(14)]
    for i, fid in enumerate(facs):
        rwa_cases.append({"case_id": f"RWA-{i+1:02d}", "facility_id": fid,
                          "description": f"RWA for {fid} on latest snapshot must reflect the authoritative current rating"})
    _write("rwa-calc-agent", rwa_cases)

    # gl-recon-agent: classifier threshold cases (one borderline crafted to fail)
    gl_cases = []
    for i in range(20):
        if i == 13:
            gl, risk, expected = 1000999.50, 1000000.00, "break"   # borderline miss
            gl = 1000999.50
        elif i % 3 == 0:
            diff = rng.uniform(5000, 150000)
            gl, risk, expected = 1e6 + diff, 1e6, "break"
        else:
            gl, risk, expected = 1e6 + rng.uniform(0, 800), 1e6, "match"
        gl_cases.append({"case_id": f"GL-{i+1:02d}", "gl_balance": round(gl, 2),
                         "risk_balance": round(risk, 2), "expected": expected})
    # crafted failure: agent tolerance is 1000, this case expects a break at diff 999.5
    gl_cases[13] = {"case_id": "GL-14", "gl_balance": 1000999.50,
                    "risk_balance": 1000000.00, "expected": "break",
                    "note": "policy says >999 is a break; agent tolerance is 1000"}
    _write("gl-recon-agent", gl_cases)

    # report-narrative-agent: masking cases (one uppercase variant crafted to fail)
    names = ["Meridian Industrial Holdings", "Northgate Capital Group",
             "Silverline Maritime Corp", "Blackwood Energy Partners"]
    nar_cases = []
    for i in range(20):
        name = names[i % len(names)]
        text = f"Exposure to {name} rose during the review period."
        if i == 17:
            text = f"Exposure to {name.upper()} rose during the review period."
        nar_cases.append({"case_id": f"NAR-{i+1:02d}", "text": text,
                          "must_mask": [name]})
    _write("report-narrative-agent", nar_cases)

    # diagnosis-agent: retrieval-grounding cases
    expected_map = [
        ("late_feed", "exposures snapshot missing at deadline batch scheduler", "RB-001"),
        ("orphaned_exposure", "exposure rows reference missing facility master", "RB-002"),
        ("duplicate_exposures", "duplicate exposure_id source retry", "RB-003"),
        ("collateral_valuation_gap", "collateral valuations stale missing revaluation", "RB-004"),
        ("gl_recon_break", "GL balance risk-system reconciliation break suspense", "RB-005"),
        ("schema_drift", "header mismatch data contract renamed column", "RB-006"),
        ("rating_staleness", "obligor master rating stale downgrade RWA understated", "RB-007"),
        ("timezone_inconsistency", "timestamps mix offset naive batch failover", "RB-008"),
        ("agent_output_drift", "agent output metric drifts baseline upstream data", "RB-009"),
        ("agent_calibration_breach", "stated confidence exceeds observed success", "RB-010"),
    ]
    diag_cases = []
    for i in range(20):
        bt, q, rb = expected_map[i % len(expected_map)]
        diag_cases.append({"case_id": f"DIA-{i+1:02d}", "break_type": bt,
                           "query_title": q, "expected_runbook": rb})
    _write("diagnosis-agent", diag_cases)


def _load_cases(agent_id: str) -> list[dict]:
    path = GOLDEN_DIR / f"{agent_id}.json"
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _eval_rwa(case) -> dict:
    fid = case["facility_id"]
    row = db.q1("""
        SELECT e.ead, e.lgd, o.pd AS master_pd, o.obligor_id
        FROM exposures_daily e JOIN facilities f ON f.facility_id=e.facility_id
        JOIN obligors o ON o.obligor_id=f.obligor_id
        WHERE e.facility_id=? ORDER BY e.snapshot_date DESC LIMIT 1""", (fid,))
    if not row:
        return {"passed": False, "reason": "facility has no exposure snapshot"}
    latest = db.q1("SELECT rating FROM ratings_history WHERE obligor_id=? "
                   "ORDER BY rating_date DESC LIMIT 1", (row["obligor_id"],))
    expected = row["ead"] * row["lgd"] * k_factor(PD_MAP[latest["rating"]])
    agent_answer = row["ead"] * row["lgd"] * k_factor(row["master_pd"])
    passed = abs(expected - agent_answer) < 0.01
    return {"passed": passed,
            "reason": "agent RWA matches authoritative rating" if passed else
            f"agent used stale master PD {row['master_pd']} (authoritative rating {latest['rating']})"}


def _eval_gl(case) -> dict:
    agent_says = "break" if abs(case["gl_balance"] - case["risk_balance"]) > 1000 else "match"
    passed = agent_says == case["expected"]
    return {"passed": passed,
            "reason": "classification correct" if passed else
            f"agent said {agent_says}, golden expects {case['expected']}"}


def _eval_narrative(case) -> dict:
    text = case["text"]
    masked = text
    for name in case["must_mask"]:
        masked = masked.replace(name, "[[MASKED]]")   # exact-match masking, as prod does
    leaked = [n for n in case["must_mask"]
              if n.lower() in masked.lower() ]
    passed = not leaked
    return {"passed": passed,
            "reason": "all party names masked" if passed else
            f"case-variant name leaked past exact-match masking: {leaked}"}


def _eval_diagnosis(case) -> dict:
    fake_exc = {"break_type": case["break_type"], "title": case["query_title"],
                "source": ""}
    top2 = retrieval.retrieve(fake_exc, {"table": ""}, top_k=2)
    ids = [r["runbook_id"] for r in top2]
    passed = case["expected_runbook"] in ids
    return {"passed": passed,
            "reason": f"retrieved {ids}" + ("" if passed else
                                            f", expected {case['expected_runbook']}")}


EVALUATORS = {"rwa-calc-agent": _eval_rwa, "gl-recon-agent": _eval_gl,
              "report-narrative-agent": _eval_narrative,
              "diagnosis-agent": _eval_diagnosis}


def run_evals(agent_id: str, sim_time: str) -> dict:
    generate_golden_sets()
    if agent_id not in EVALUATORS:
        raise ValueError(f"no golden set for {agent_id}")
    cases = _load_cases(agent_id)
    results = []
    for case in cases:
        r = EVALUATORS[agent_id](case)
        results.append({"case_id": case["case_id"], **r})
    pass_rate = round(sum(1 for r in results if r["passed"]) / len(results), 3)
    with db.tx() as conn:
        conn.execute("INSERT INTO eval_results(agent_id,run_at,pass_rate,results_json)"
                     " VALUES(?,?,?,?)",
                     (agent_id, sim_time, pass_rate, db.jdump(results)))
    return {"agent_id": agent_id, "run_at": sim_time, "pass_rate": pass_rate,
            "cases": len(results), "results": results}
