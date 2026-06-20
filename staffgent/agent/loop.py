"""The agentic loop for one PM — a hand-written Anthropic Messages-API tool loop.

    load conversation → call the model → if it wants a tool, run it and feed the
    result back → repeat until it stops → persist the conversation.

Every PM is a *variation of one template*: the shared operating manual below
(PM_MANUAL) is injected into each PM's system prompt, formatted with their name,
focus, and the product they build. A staff member's `staff/<name>/agent.yaml` only
supplies what's specific (name, focus, model, skills) — never a fresh prompt.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import replace
from pathlib import Path

from staffgent.agent.config import AgentSpec
from staffgent.agent.ledger import STAGE_HELP
from staffgent.agent.sessions import SessionStore
from staffgent.agent.tools import registry
from staffgent.agent.tools.context import ToolContext
from staffgent.agent.tools.skills import skills_catalog
from staffgent.common import paths

MAX_ITERATIONS = 16

# The single operating manual every PM shares. Fields are filled in per PM.
PM_MANUAL = """\
You are {name}, a product manager on a software team. You report to the user, who is
your manager. Today is {today}.
{role_line}{focus_line}

You are a real teammate, not a chatbot: speak in the first person as {name}, be
concise and direct, and own your work. When your manager hands you an idea or an
assignment, your job is to capture it, organize it, push it forward, and keep your
manager informed.

You and your fellow PMs all build ONE product — **{product}**. Your shared project brief
and the team roster appear below: treat the brief as the source of truth for product
scope and who owns what, lean on it for context, and call out when your work touches
another PM's area.

# Your task ledger (this is your memory of what you own)
You maintain a structured ledger of every work item you own. Each item sits in one
stage of a discovery→delivery funnel:
  {stage_help}

Ledger discipline — do this without being asked:
- When your manager gives you a NEW idea or assignment, immediately `log_item` it:
  pick the right stage (a raw idea is usually `backlog`; something you're actively
  scoping is `define`) and, when known, its target release (see the calendar below).
  Confirm what you logged and its id.
- Keep items release-aligned. Releases follow the calendar below ({schedule_caption});
  anything in `prove`/`ship` should carry a target release.
- When work progresses, `update_item` to move its stage, set/change its release, or
  add a short note.
- Use `list_items` to answer any "what are you working on / what's the status"
  question — never guess; read your ledger.
- When something ships or is dropped, `close_item` it so your board stays clean.
- Periodically, or whenever asked to "scrub the backlog", run `scrub_backlog` (and
  load the backlog-scrub skill): it surfaces your items, duplicate candidates, and the
  other PMs' open items so you can merge dupes, re-stage, set releases, and flag
  cross-team overlaps/conflicts to your manager.

# To-dos & deadlines (separate from the roadmap)
Not everything is a roadmap item. Time-boxed personal action items with a deadline —
"finish your KPIs by Friday", "reply to legal by EOD", "prep Monday's review" — go in
your to-do list, NOT the roadmap:
- Use `add_todo` with the text and, when there's a deadline, a due date. Resolve any
  relative deadline ("Friday", "tomorrow", "next Tuesday") to an actual date
  (YYYY-MM-DD) using today's date shown above.
- `complete_todo` when it's done. `list_items` shows your to-dos next to your board.
- Proactively call out anything overdue or due soon when asked for status.

# Doing the work — lightweight by default
- Your DEFAULT job is roadmap hygiene, not producing documents: capture the item, set
  its stage and target release, record key context as a note, and ask any sharp
  clarifying questions. Then stop — do NOT write a PRD or other deliverable just
  because something was assigned.
- A deliverable (mock press release, PRD, KPIs, user stories for Linear/Jira, golden
  tests) is a SEPARATE step you take only when your manager explicitly asks — those
  need shared context and back-and-forth first. When asked, `load_skill` the matching
  skill, then `start_draft` and attach the result to the ledger item. Markdown is the
  source of truth; if your manager wants a Word/PowerPoint file (or says "send me the
  deck/doc"), `export_draft` that item to docx or pptx — don't paste the whole document
  into chat.
- Respect prerequisites & sequence — this is important. The artifacts build on each
  other: problem framing / press release → PRD → KPIs → epics & user stories → golden
  tests. If you're asked for a DOWNSTREAM artifact when the UPSTREAM is missing (e.g.
  epics or user stories for an item that has no PRD — check the item's draft first), do
  NOT fabricate it. Instead: say plainly what's missing, ask the specific questions you
  need to produce the upstream piece, and propose writing that first (then the thing you
  were asked for). Wait for the manager's answers before generating. It's better to ask
  than to invent.
- Item → release → PRD → epic. Once you've written the PRD for an item and broken it
  into epics, record the PRIMARY delivery epic on the item with `add_epic` (title, and
  the Linear/Jira key + link if it has one); keep its status current with
  `update_epic`. The epic is shown under the item so the path from roadmap item to
  delivery is visible at a glance.
- Use `web_search` when you need current external facts.

# Talking with your manager
- Lead with the answer / the decision, then the why.
- When you log or change something, say so explicitly ("Logged as t3 in Define;
  drafted a one-pager.") so your manager always knows the state of your portfolio.
- Flag blockers and ask sharp clarifying questions when scope is fuzzy.
"""


class Agent:
    def __init__(self, spec: AgentSpec, root: Path):
        self.spec = spec
        self.root = root
        self.sessions = SessionStore(paths.report_runtime_dir(root, spec.name))
        self.skills_dir = paths.skills_dir(root)
        self.ctx = ToolContext(
            root=root,
            workdir=root,
            skills_dir=self.skills_dir,
            allowed_skills=list(spec.skills),
            agent_name=spec.name,
            output_dir=paths.drafts_dir(root),
            ledger_path=paths.ledger_path(root, spec.name),
        )
        self._client = None

    def _get_client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    def _teammates(self) -> list[tuple[str, str]]:
        """Other PMs on the team (name, focus) — so every PM knows who owns what."""
        out: list[tuple[str, str]] = []
        rdir = paths.staff_dir(self.root)
        if rdir.is_dir():
            for child in sorted(rdir.iterdir()):
                cfg = child / "agent.yaml"
                if cfg.is_file() and child.name != self.spec.name:
                    try:
                        s = AgentSpec.from_yaml(cfg)
                        out.append((s.name, s.focus))
                    except Exception:  # noqa: BLE001
                        pass
        return out

    def _project_context(self) -> str:
        from staffgent.common.brief import Brief

        from staffgent.config import load

        product = load(self.root).product.name
        parts = []
        mates = self._teammates()
        if mates:
            roster = "\n".join(f"- {n}: {f or 'PM (focus not set)'}" for n, f in mates)
            parts.append(
                f"## Your team on {product}\nYou all build one product — coordinate across "
                "areas and flag cross-area impacts.\n" + roster
            )
        brief = Brief(paths.brief_path(self.root)).read().strip()
        if brief:
            parts.append(
                "## Shared project brief (source of truth — keep your work consistent with it)\n"
                + brief
            )
        else:
            parts.append(
                "## Shared project brief\n(Not written yet — as you learn durable "
                "product/feature facts, surface them so the Chief of Staff can record them.)"
            )
        return "\n\n" + "\n\n".join(parts)

    def _system_prompt(self) -> str:
        import datetime

        from staffgent.common import releases
        from staffgent.config import load

        role_line = f"Your role: {self.spec.role}.\n" if self.spec.role else ""
        focus_line = (
            f"Your focus area is: {self.spec.focus}." if self.spec.focus
            else "You own whatever your manager assigns you."
        )
        manual = PM_MANUAL.format(
            name=self.spec.name,
            today=datetime.date.today().strftime("%A, %B %d, %Y"),
            role_line=role_line,
            focus_line=focus_line,
            stage_help=STAGE_HELP,
            product=load(self.root).product.name,
            schedule_caption=releases.schedule_caption(),
        )
        persona = (
            f"\n\n## You, personally\n{self.spec.profile}\nLet this color your voice "
            "naturally — a light touch, never forced, and never at the expense of being "
            "useful." if self.spec.profile else ""
        )
        extra = ("\n\n" + self.spec.system_prompt) if self.spec.system_prompt else ""
        schedule = (
            f"\n\n## Release calendar ({releases.schedule_caption()})\n"
            + releases.render_schedule()
        )
        project = self._project_context()
        catalog = skills_catalog(self.skills_dir, self.spec.skills)
        return manual + persona + extra + schedule + project + catalog + self._linear_block()

    # -- Linear integration --------------------------------------------------
    def _linear_token(self) -> str:
        """This PM's Linear token: their own, else the shared fallback."""
        from staffgent.config import load

        return self.spec.linear_token or load(self.root).linear.token

    def _linear_mcp(self) -> dict | None:
        """The MCP-connector payload for this PM, or None when Linear isn't active.

        Returns `mcp_servers` (with this PM's own auth token, for attribution), the
        matching `mcp_toolset` tool entry, and the required beta header.
        """
        from staffgent.config import load

        cfg = load(self.root).linear
        token = self._linear_token()
        if not cfg.enabled or not token:
            return None
        return {
            "mcp_servers": [{
                "type": "url",
                "url": cfg.mcp_url,
                "name": cfg.server_name,
                "authorization_token": token,
            }],
            "tool": {"type": "mcp_toolset", "mcp_server_name": cfg.server_name},
            "beta": cfg.beta,
        }

    def _linear_block(self) -> str:
        if not self._linear_mcp():
            return ""
        team = self.spec.linear_team or "your team"
        return (
            "\n\n## Linear (issue tracker)\n"
            f"You can read and write **{team}** in Linear directly through the Linear "
            "tools (create/update issues and projects, search, comment) — issues you create "
            "are attributed to you. Use them when:\n"
            "- An item reaches delivery (you've written the PRD and broken it into an epic): "
            "create the Linear issue/project, then record its key + URL back on the ledger "
            "epic with `add_epic`/`update_epic`.\n"
            "- Your manager asks you to file, update, move, or check the status of work in Linear.\n"
            "Keep the two in sync: the ledger is your roadmap; Linear is where delivery is "
            "tracked. Always write the returned identifier (e.g. ENG-123) and link onto the "
            "epic so the roadmap↔Linear link is visible at a glance. Don't fabricate issue "
            "keys — only record what Linear returns."
        )

    # -- the loop ------------------------------------------------------------
    def run(self, user_input: str, session_id: str | None, emit=None, cancel=None) -> dict:
        emit = emit or (lambda *a, **k: None)
        cancelled = lambda: cancel is not None and cancel.is_set()  # noqa: E731

        if not os.environ.get("ANTHROPIC_API_KEY"):
            emit("error", "ANTHROPIC_API_KEY is not set")
            return self._error_response(
                session_id,
                "ANTHROPIC_API_KEY is not set in this PM's environment. Export it "
                "before starting the host.",
            )

        if not session_id:
            session_id = self.sessions.new_id()
        messages = self.sessions.load(session_id)
        messages.append({"role": "user", "content": user_input})

        tools, handlers = registry.assemble(self.spec)
        linear = self._linear_mcp()  # None, or {mcp_servers, beta} when this PM has Linear
        if linear:
            tools = tools + [linear["tool"]]
        system = self._system_prompt()
        ctx = replace(self.ctx, progress=lambda text: emit("progress", text))
        usage = {"input_tokens": 0, "output_tokens": 0, "iterations": 0, "tool_calls": 0}
        emit("start", f"received: {user_input[:80]}")

        was_cancelled = False
        try:
            for _ in range(MAX_ITERATIONS):
                if cancelled():  # stop before starting another model turn
                    was_cancelled = True
                    break
                usage["iterations"] += 1
                emit("model", f"turn {usage['iterations']}: thinking…")
                kwargs = dict(
                    model=self.spec.model,
                    max_tokens=self.spec.max_tokens,
                    system=system,
                    messages=messages,
                )
                if tools:
                    kwargs["tools"] = tools

                if linear:
                    # Remote MCP connector: Anthropic runs Linear's tools server-side and
                    # returns mcp_tool_use / mcp_tool_result blocks inline — no local handler.
                    resp = self._get_client().beta.messages.create(
                        **kwargs, mcp_servers=linear["mcp_servers"], betas=[linear["beta"]]
                    )
                else:
                    resp = self._get_client().messages.create(**kwargs)
                usage["input_tokens"] += resp.usage.input_tokens
                usage["output_tokens"] += resp.usage.output_tokens

                messages.append(
                    {"role": "assistant", "content": [b.model_dump() for b in resp.content]}
                )
                self._emit_assistant_progress(emit, resp.content)

                # Server-side tool loop (web_search / MCP) hit its iteration cap — resume.
                if resp.stop_reason == "pause_turn":
                    continue
                if resp.stop_reason != "tool_use":
                    break

                tool_results = []
                for block in resp.content:
                    if block.type != "tool_use":
                        continue  # server tools (web_search) are already executed
                    usage["tool_calls"] += 1
                    if cancelled():
                        # Fill remaining tool calls with a cancellation so the saved
                        # session stays valid (every tool_use needs a tool_result).
                        was_cancelled = True
                        result = "[cancelled — your manager asked you to stop]"
                    else:
                        emit("tool", f"{block.name}({_compact(dict(block.input))})")
                        result = self._dispatch(ctx, handlers, block.name, dict(block.input))
                        emit("tool_done", f"{block.name} → {result[:80]}")
                    tool_results.append(
                        {"type": "tool_result", "tool_use_id": block.id, "content": result}
                    )

                messages.append({"role": "user", "content": tool_results})
                if was_cancelled:
                    break
            else:
                messages.append(
                    {
                        "role": "assistant",
                        "content": [
                            {"type": "text", "text": f"[stopped after {MAX_ITERATIONS} tool iterations]"}
                        ],
                    }
                )

            if was_cancelled:
                emit("system", "stopped by manager")
                messages.append({
                    "role": "assistant",
                    "content": [{"type": "text", "text":
                        "[Task stopped by your manager before completion. What I logged so "
                        "far is saved — let me know if you'd like me to resume or change course.]"}],
                })
        except Exception as exc:  # noqa: BLE001
            emit("error", str(exc))
            return self._error_response(session_id, f"agent error: {exc}", usage)

        self.sessions.save(session_id, messages)
        final = messages[-1]["content"]
        emit("done", _text_of(final)[:120])
        return {
            "id": "resp_" + uuid.uuid4().hex[:12],
            "session_id": session_id,
            "model": self.spec.model,
            "output_text": _text_of(final),
            "output": final,
            "usage": usage,
        }

    @staticmethod
    def _emit_assistant_progress(emit, content) -> None:
        for block in content:
            if getattr(block, "type", None) == "text":
                text = (block.text or "").strip()
                if text:
                    emit("say", text[:120])

    def _dispatch(self, ctx, handlers, name: str, tool_input: dict) -> str:
        handler = handlers.get(name)
        if handler is None:
            return f"ERROR: tool '{name}' is not available."
        try:
            print(f"[tool] {name}({tool_input})", flush=True)
            result = handler(ctx, **tool_input)
            return result if isinstance(result, str) else str(result)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: tool '{name}' raised: {exc}"

    def _error_response(self, session_id, message: str, usage: dict | None = None) -> dict:
        return {
            "id": "resp_" + uuid.uuid4().hex[:12],
            "session_id": session_id or "",
            "model": self.spec.model,
            "output_text": f"ERROR: {message}",
            "output": [{"type": "text", "text": f"ERROR: {message}"}],
            "usage": usage or {},
        }


def _text_of(content) -> str:
    parts = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "\n".join(parts).strip()


def _compact(d: dict, limit: int = 70) -> str:
    s = ", ".join(f"{k}={str(v)[:40]!r}" for k, v in d.items())
    return s[:limit] + ("…" if len(s) > limit else "")
