"""Background diagnosis worker: exceptions are diagnosed off the replay
thread so the UI stays live while the LLM call runs. Synchronous mode is
used by tests and instant-load."""
import queue
import threading

from ..app import db

_queue: "queue.Queue[str]" = queue.Queue()
_thread = None
synchronous = False


def enqueue(exception_id: str):
    from ..workflow import engine as wf
    if synchronous:
        wf.process_exception(exception_id, db.state_get("sim_time") or "")
    else:
        _queue.put(exception_id)


def _loop():
    from ..workflow import engine as wf
    while True:
        exc_id = _queue.get()
        try:
            wf.process_exception(exc_id, db.state_get("sim_time") or "")
        except Exception:
            import traceback
            traceback.print_exc()
        finally:
            _queue.task_done()


def start():
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True, name="diagnosis-worker")
        _thread.start()
