"""RiskLens agent telemetry SDK.

Drop-in observability for any AI agent: one decorator (or context manager)
publishes an OpenTelemetry-inspired event to the RiskLens telemetry API.

    from sdk.risklens_agent import observe_agent, observe_run

    @observe_agent(agent_id="rwa-calc-agent", agent_name="RWA Calculation Agent",
                   agent_version="1.4.2", model="claude-sonnet-4-6",
                   task_type="rwa_batch")
    def run_batch(run):                      # `run` is injected: set outcome fields on it
        run.confidence = 0.94
        run.upstream_data_refs = ["exposures_daily", "ratings_history"]
        ...

By default events POST to http://localhost:8000/api/v1/agent-telemetry;
pass transport=<callable> to deliver in-process.
"""
import json
import time
import urllib.request
import uuid
from contextlib import contextmanager

DEFAULT_ENDPOINT = "http://localhost:8000/api/v1/agent-telemetry"


class RunContext:
    """Mutable per-run record. Set fields inside the observed function."""

    def __init__(self):
        self.confidence = None
        self.outcome = "success"          # success | failure | escalated | overridden
        self.human_override = False
        self.input_tokens = 0
        self.output_tokens = 0
        self.cost_estimate = 0.0
        self.guardrail_events = []
        self.upstream_data_refs = []
        self.output_metric = None
        self.error = None
        self.timestamp = None             # defaults to wall clock; replay sets sim time


def _post_http(event: dict, endpoint: str):
    req = urllib.request.Request(
        endpoint, data=json.dumps(event).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(req, timeout=5)


@contextmanager
def observe_run(agent_id, agent_name, agent_version, model, task_type,
                transport=None, endpoint=DEFAULT_ENDPOINT):
    """Context-manager form: `with observe_run(...) as run:`"""
    run = RunContext()
    started = time.perf_counter()
    try:
        yield run
    except Exception as e:
        run.outcome, run.error = "failure", str(e)
        raise
    finally:
        event = {
            "event_id": uuid.uuid4().hex, "agent_id": agent_id,
            "agent_name": agent_name, "agent_version": agent_version,
            "model": model, "task_type": task_type, "run_id": uuid.uuid4().hex[:12],
            "timestamp": run.timestamp or time.strftime("%Y-%m-%dT%H:%M:%S"),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "input_tokens": run.input_tokens, "output_tokens": run.output_tokens,
            "cost_estimate": run.cost_estimate, "confidence": run.confidence,
            "outcome": run.outcome, "human_override": run.human_override,
            "guardrail_events": run.guardrail_events,
            "upstream_data_refs": run.upstream_data_refs,
            "error": run.error, "output_metric": run.output_metric,
        }
        try:
            (transport or (lambda ev: _post_http(ev, endpoint)))(event)
        except Exception:
            pass  # observability must never break the observed agent


def observe_agent(**kwargs):
    """Decorator form. The wrapped function receives `run` as first argument."""
    def decorator(fn):
        def wrapper(*args, **fkwargs):
            with observe_run(**kwargs) as run:
                return fn(run, *args, **fkwargs)
        wrapper.__name__ = fn.__name__
        return wrapper
    return decorator
