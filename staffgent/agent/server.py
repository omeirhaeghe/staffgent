"""The PM's HTTP API — a minimal async server. One per running PM process.

Turns run asynchronously: `POST /responses` starts the turn in a background thread
and returns a `run_id`; progress is exposed as a growing event list per run.

  POST /responses        -> {run_id, session_id, status:"running"}   (?wait=true blocks)
  GET  /runs             -> recent runs
  GET  /runs/{run_id}    -> {status, events[], result?}
  GET  /ledger           -> this PM's open work items
  GET  /health           -> liveness
"""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from pathlib import Path

from fastapi import FastAPI, HTTPException

from staffgent.agent.config import AgentSpec
from staffgent.agent.ledger import Ledger
from staffgent.agent.loop import Agent
from staffgent.agent.tools import registry
from staffgent.common import paths
from staffgent.common.schemas import HealthResponse, ResponsesRequest

MAX_RUNS_KEPT = 100


class Run:
    def __init__(self, run_id: str, session_id: str, prompt: str):
        self.id = run_id
        self.session_id = session_id
        self.prompt = prompt
        self.status = "running"  # running | done | error
        self.events: list[dict] = []
        self.result: dict | None = None
        self.cancel = threading.Event()  # set to ask the loop to stop cooperatively

    def emit(self, kind: str, text: str) -> None:
        # Collapse to one line — these are status-feed entries, not the final reply.
        one_line = " ".join((text or "").split())
        self.events.append({"i": len(self.events), "kind": kind, "text": one_line})

    def summary(self) -> dict:
        return {
            "run_id": self.id,
            "session_id": self.session_id,
            "status": self.status,
            "prompt": self.prompt[:80],
            "events": len(self.events),
            "last": self.events[-1] if self.events else None,
        }

    def detail(self) -> dict:
        return {
            "run_id": self.id,
            "session_id": self.session_id,
            "status": self.status,
            "prompt": self.prompt,
            "events": self.events,
            "result": self.result,
        }


def create_app(spec: AgentSpec, root: Path) -> FastAPI:
    app = FastAPI(title=f"staffgent:{spec.name}")
    agent = Agent(spec, root)
    runs: "OrderedDict[str, Run]" = OrderedDict()
    session_locks: dict[str, threading.Lock] = {}
    locks_guard = threading.Lock()

    def _session_lock(session_id: str) -> threading.Lock:
        with locks_guard:
            return session_locks.setdefault(session_id, threading.Lock())

    def _execute(run: Run, prompt: str) -> None:
        with _session_lock(run.session_id):
            try:
                result = agent.run(prompt, run.session_id, emit=run.emit, cancel=run.cancel)
                run.result = result
                run.status = "error" if result["output_text"].startswith("ERROR:") else "done"
            except Exception as exc:  # noqa: BLE001
                run.emit("error", str(exc))
                run.result = {"output_text": f"ERROR: {exc}", "output": [], "usage": {}}
                run.status = "error"

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        tools, _ = registry.assemble(spec)
        tool_names = [t.get("name", t.get("type", "?")) for t in tools]
        return HealthResponse(name=spec.name, model=spec.model, tools=tool_names)

    @app.get("/ledger")
    def ledger() -> dict:
        store = Ledger(paths.ledger_path(root, spec.name))
        return {"pm": spec.name, "items": store.items(include_closed=False)}

    @app.post("/responses")
    def responses(req: ResponsesRequest, wait: bool = False) -> dict:
        session_id = req.session_id or agent.sessions.new_id()
        run = Run("run_" + uuid.uuid4().hex[:10], session_id, req.input)
        runs[run.id] = run
        while len(runs) > MAX_RUNS_KEPT:
            runs.popitem(last=False)

        if wait:
            _execute(run, req.input)
            return run.detail()
        threading.Thread(target=_execute, args=(run, req.input), daemon=True).start()
        return {"run_id": run.id, "session_id": session_id, "status": "running"}

    @app.post("/cancel")
    def cancel(run_id: str | None = None) -> dict:
        """Ask in-flight work to stop. Cancels one run (run_id) or all running runs."""
        n = 0
        for r in runs.values():
            if r.status == "running" and (run_id is None or r.id == run_id):
                r.cancel.set()
                n += 1
        return {"pm": spec.name, "cancelled": n}

    @app.get("/runs")
    def list_runs() -> dict:
        return {"pm": spec.name, "runs": [r.summary() for r in reversed(runs.values())]}

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        run = runs.get(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="run not found")
        return run.detail()

    return app
