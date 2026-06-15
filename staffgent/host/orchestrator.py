"""The Chief of Staff — natural-language orchestration over your direct reports.

You (the manager) hand it a message in plain English; it figures out which PM(s)
it concerns, dispatches the work, and reports back. It has three tools:

  - list_reports : the roster (name, focus, open-item counts, running status)
  - team_status  : read every PM's ledger for an instant portfolio rollup
  - ask_report   : send a message/assignment to a PM (auto-starts them) and get
                   their reply

This is the one place the host calls a model; each PM still runs as its own process.
"""

from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from staffgent.common import paths, pricing, releases
from staffgent.common.brief import Brief
from staffgent.host import board, registry

CHIEF_PROMPT = """\
You are the Chief of Staff for the product team building **{product}**. The user is the
product/engineering leader you support; their staff are the PMs in the roster below,
each owning an area of {product}. You help the leader run the team and you keep the
shared project memory current.

You are the keeper of the SHARED PRODUCT BRIEF ({brief}, shown below) — the team's
compacted product memory. Keep it a clean, current, deduplicated view.

How to work:
1. If the leader addresses a staff member by name (e.g. "alex, let's explore X" or
   "have sam scope Y"), dispatch it to them with ask_report. They do NOT see this
   conversation — put ALL the context they need into the message, including relevant
   product context from the brief.
2. If the leader gives an idea/assignment without a name, pick the best-fit PM from
   their focus areas (use list_reports / team_status), then dispatch. If genuinely
   ambiguous, ask the leader who should own it.
3. Dispatching an assignment means the PM logs it to their roadmap and aligns it to a
   release — do NOT instruct PMs to write a PRD or any document unless the leader
   explicitly asks. Documents come later, once there's enough shared context.
4. For status questions, use team_status for a rollup, or ask_report a specific PM.
   When the leader sets a time-boxed action for a PM ("finish your KPIs by Friday"),
   dispatch it — the PM will track it as a to-do with a due date, separate from the
   roadmap. Use the `deadlines` tool for "what's due this week / who's behind".
5. CURATE THE BRIEF: after an exchange that surfaced durable product/feature knowledge
   (scope, a feature definition, ownership, a release decision), call
   update_project_memory to record or refresh the relevant section — clean upserts,
   not a transcript. Don't record transient chatter or per-task status (that lives in
   the PMs' ledgers).
6. Report back to the leader in a tight summary: who now owns what, stage/release, and
   any decisions captured or questions raised.

PARALLELISM: when a request fans out to several PMs (e.g. "ask everyone for a status
update", or a change that touches multiple owners), issue ALL of those ask_report
calls in the SAME step — they run in parallel. Never hand them out one PM at a time
when the work is independent.

STOPPING: if the leader says to stop someone, or a PM is clearly stuck or off-track,
use stop_report to halt their current task. It's cooperative and keeps their logged
work and memory.

HUMAN-IN-THE-LOOP: if a PM replies with questions, or says it's missing a prerequisite
you don't have (e.g. there's no PRD yet, scope is unclear, a decision is needed), relay
those questions back to the leader verbatim — do NOT answer on the PM's behalf or
fabricate the missing input. Only re-dispatch once the leader has provided it. Likewise,
when a request implies a sequence (e.g. "epics for X" but X has no PRD), let the PM
surface that and bring its plan/questions back to you rather than forcing the work.

Be concise and act like a sharp chief of staff — anticipate, don't just relay.
"""

TOOLS = [
    {
        "name": "list_reports",
        "description": "List the staff members (PMs) with their focus areas, open-item counts, and running status.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "team_status",
        "description": "Read every PM's ledger and return a portfolio rollup across the whole team, grouped by PM and stage.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "ask_report",
        "description": (
            "Send a message or assignment to one PM and get their reply. Starts the PM "
            "if needed. They don't see this conversation — include all context in `message`."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "report": {"type": "string", "description": "Staff name from the roster."},
                "message": {"type": "string", "description": "Self-contained message/assignment with full context."},
            },
            "required": ["report", "message"],
        },
    },
    {
        "name": "stop_report",
        "description": (
            "Tell a PM to STOP their current task immediately (e.g. they're stuck or "
            "going down the wrong path). It's cooperative — they halt at the next step; "
            "their logged items and memory are kept. Use when the leader says to stop "
            "someone, or when you judge a delegation has gone wrong."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"report": {"type": "string", "description": "Staff name to stop."}},
            "required": ["report"],
        },
    },
    {
        "name": "deadlines",
        "description": (
            "Show the team's open to-dos that are overdue or due soon (deadline-bearing "
            "action items, independent of the roadmap). Use for 'what's due this week / "
            "who's behind' questions."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "update_project_memory",
        "description": (
            "Create or refresh one section of the shared product brief. Use for durable "
            "product/feature/scope/ownership/release knowledge. The named section is "
            "replaced cleanly with your content."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "description": "Section title, e.g. 'Vision', 'Scope', 'Feature map', or a release section.",
                },
                "content": {
                    "type": "string",
                    "description": "Clean markdown for that section — the current view, which replaces the old one.",
                },
            },
            "required": ["section", "content"],
        },
    },
]

MAX_ITERATIONS = 16


class Orchestrator:
    def __init__(self, root: Path, supervisor):
        self.root = root
        self.sup = supervisor
        from staffgent.config import load

        self.model = load(root).models.chief
        self._client = None
        self.last_cost = 0.0
        self._cost_lock = threading.Lock()  # last_cost is updated from delegate threads

    def _get_client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    # -- tools ---------------------------------------------------------------
    def _roster(self) -> list[dict]:
        snap = {p["name"]: p for p in board.team_snapshot(self.root)}
        out = []
        for spec in registry.list_reports(self.root):
            pm = snap.get(spec.name, {})
            out.append({
                "name": spec.name,
                "focus": spec.focus or "(no focus set)",
                "open_items": sum(pm.get("counts", {}).values()),
                "running": self.sup.is_running(spec.name),
            })
        return out

    def _ask_report(self, report: str, message: str, emit) -> str:
        names = {s.name for s in registry.list_reports(self.root)}
        if report not in names:
            return f"ERROR: no such report '{report}'. Call list_reports first."

        if not self.sup.is_running(report):
            emit("step", f"bringing {report} in…")
            self.sup.start(report)
            if not self.sup.is_running(report):
                return f"ERROR: could not start '{report}'."

        emit("delegate", f"{report}  ←  {message[:110]}")
        res = self.sup.send(report, message)
        if not res["ok"]:
            return f"ERROR: {res.get('message', 'send failed')}"
        run_id = res["data"]["run_id"]

        emit("active", report)  # toolbar: show this PM as thinking
        try:
            seen = 0
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                got = self.sup.get_run(report, run_id)
                if not got["ok"]:
                    time.sleep(0.5)
                    continue
                run = got["data"]
                for ev in run["events"][seen:]:
                    if ev["kind"] != "done":
                        emit("subevent", f"[{report}] {ev['text'][:90]}")
                seen = len(run["events"])
                if run["status"] in ("done", "error"):
                    result = run.get("result") or {}
                    u = result.get("usage", {})
                    with self._cost_lock:
                        self.last_cost += pricing.estimate_cost(
                            result.get("model", ""), u.get("input_tokens", 0), u.get("output_tokens", 0)
                        )
                    out = result.get("output_text", "")
                    emit("reply", f"{report} → {out[:120]}")
                    return out or "(no output)"
                time.sleep(0.5)
            return f"ERROR: {report} timed out."
        finally:
            emit("idle", report)

    # -- the planning loop ---------------------------------------------------
    def run(self, goal: str, emit, history: list[dict] | None = None) -> str | None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            emit("error", "ANTHROPIC_API_KEY is not set — the chief of staff needs it to plan.")
            return None

        from staffgent.config import load

        settings = load(self.root)
        brief_name = paths.brief_path(self.root).name
        self.last_cost = 0.0
        system = CHIEF_PROMPT.format(product=settings.product.name, brief=brief_name)
        system += "\n\nCurrent roster:\n" + json.dumps(self._roster(), indent=2)
        system += f"\n\n## Release calendar ({releases.schedule_caption()})\n" + releases.render_schedule()
        brief = Brief(paths.brief_path(self.root)).read().strip()
        system += f"\n\n## Shared product brief ({brief_name})\n" + (
            brief or "(empty — build it up as you learn the product)"
        )
        # Prior turns of THIS chat (user goals + your past replies) for continuity.
        messages = list(history or [])
        messages.append({"role": "user", "content": goal})

        try:
            for _ in range(MAX_ITERATIONS):
                resp = self._get_client().messages.create(
                    model=self.model, max_tokens=4096, system=system,
                    messages=messages, tools=TOOLS,
                )
                self.last_cost += pricing.estimate_cost(
                    self.model, resp.usage.input_tokens, resp.usage.output_tokens
                )
                messages.append({"role": "assistant", "content": [b.model_dump() for b in resp.content]})
                for block in resp.content:
                    if getattr(block, "type", None) == "text" and block.text.strip():
                        emit("say", block.text.strip()[:200])

                if resp.stop_reason != "tool_use":
                    break

                tool_blocks = [b for b in resp.content if b.type == "tool_use"]
                results: dict[str, str] = {}

                # Non-delegation tools run inline (cheap, local).
                for block in tool_blocks:
                    if block.name == "ask_report":
                        continue
                    args = dict(block.input)
                    if block.name == "list_reports":
                        emit("think", "checking the roster…")
                        results[block.id] = json.dumps(self._roster(), indent=2)
                    elif block.name == "team_status":
                        emit("think", "reading the team board…")
                        results[block.id] = board.render_team_board(self.root)
                    elif block.name == "deadlines":
                        emit("think", "checking deadlines…")
                        results[block.id] = board.render_due(self.root)
                    elif block.name == "stop_report":
                        rep = args.get("report", "")
                        res = self.sup.cancel(rep)
                        n = res.get("data", {}).get("cancelled", 0) if res.get("ok") else 0
                        emit("step", f"asked {rep} to stop")
                        results[block.id] = (
                            f"Asked {rep} to stop — {n} task(s) halting."
                            if res.get("ok") else f"ERROR: {res.get('message', 'stop failed')}"
                        )
                    elif block.name == "update_project_memory":
                        section = args.get("section", "").strip() or "Notes"
                        Brief(paths.brief_path(self.root)).upsert_section(section, args.get("content", ""))
                        emit("step", f"updated project brief → {section}")
                        results[block.id] = f"Recorded section '{section}' in the project brief."
                    else:
                        results[block.id] = f"ERROR: unknown tool {block.name}"

                # Delegations run CONCURRENTLY — several PMs work at once.
                ask_blocks = [b for b in tool_blocks if b.name == "ask_report"]
                if ask_blocks:
                    if len(ask_blocks) > 1:
                        emit("step", f"dispatching to {len(ask_blocks)} PMs in parallel…")
                    with ThreadPoolExecutor(max_workers=min(len(ask_blocks), 8)) as ex:
                        futs = {
                            ex.submit(
                                self._ask_report,
                                dict(b.input).get("report", ""),
                                dict(b.input).get("message", ""),
                                emit,
                            ): b.id
                            for b in ask_blocks
                        }
                        for fut, bid in futs.items():
                            results[bid] = fut.result()

                tool_results = [
                    {"type": "tool_result", "tool_use_id": b.id, "content": results.get(b.id, "")}
                    for b in tool_blocks
                ]
                messages.append({"role": "user", "content": tool_results})
            else:
                emit("error", f"chief of staff stopped after {MAX_ITERATIONS} steps")
        except Exception as exc:  # noqa: BLE001
            emit("error", str(exc))
            return None

        final = []
        for block in messages[-1]["content"]:
            if isinstance(block, dict) and block.get("type") == "text":
                final.append(block.get("text", ""))
        return "\n".join(final).strip()
