"""The Staffgent host — an interactive console for running your team.

Type plain English and the Chief of Staff routes it to the right staff member(s).
Address one directly with `/<name> ...`. The host never calls the model itself except
through the chief of staff; staff run as their own processes.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import threading
from pathlib import Path

from staffgent.agent.ledger import Ledger, render_board, render_todos
from staffgent.common import paths, pricing
from staffgent.host import art, board, registry, render
from staffgent.host.orchestrator import Orchestrator
from staffgent.host.supervisor import Supervisor
from staffgent.host.telegram_bridge import TelegramBridge

HELP = """\
Just type what you want — the Chief of Staff routes it to the right staff member(s):
  > alex, let's explore a self-serve onboarding flow — scope it and draft a one-pager
  > what is everyone working on this week?

Commands start with "/":
  /<name> <message>     message a staff member directly (e.g. /sam define the billing revamp)
  /team                 the roster: each person, their focus, open items, in/out
  /faces                show the team's 8-bit avatars
  /board                team dashboard — open items per person by stage
  /brief                the shared product brief (compacted product memory)
  /due                  team agenda — to-dos overdue or due soon, across everyone
  /todos [name]         to-dos (deadline-bearing action items), everyone or one
  /pm <name>            one person's full ledger (items, stages, drafts, notes, to-dos)
  /drafts [name]        list draft deliverables produced (optionally for one person)
  /show <path>          render a saved draft (markdown) in the terminal
  /send <name> "<msg>" [--wait]   like /<name> but explicit; --wait blocks
  /verbose [on|off]     full step-by-step detail on/off (curated feedback always streams; ^O)
  /status               in-flight runs being tracked
  /runs <name>          a staff member's recent runs
  /logs <name> [n]      tail a staff member's process log
  /ps                   staff process status (in / out, port, pid)
  /cancel <name>        stop a staff member's current task (graceful; keeps process & memory)
  /reset [chief|all|<name>]   start a fresh conversation thread (ledgers kept)
  /in <name> | /out <name> | /restart <name>   bring someone in / send them out (out = hard kill)
  /hire <name> [focus…] add a new staff member (scaffolds staff/<name>/agent.yaml)
  /telegram <...>       run the team from your phone (token | chatid | test | off)
  /help | /quit
"""

_ICONS = {
    "start": "→", "model": "·", "say": "💬", "tool": "🔧", "tool_done": "✓",
    "progress": "  ✎", "system": "⚙", "error": "✗",
}
# Curated "as they think" feed shown by default: the agent's narration + its actions.
# Everything else (model turns, tool results, per-PM sub-events) needs ^O detail mode.
_SIGNAL_KINDS = {"say", "tool", "error", "system"}

PM_TEMPLATE = """\
name: {name}
focus: "{focus}"
# This staff member is a variation of the shared template — the operating manual and
# toolset are built in. You usually only edit `focus` (and optionally add `model:`,
# `profile:`, `role:`). The model defaults to [models].staff in staffgent.toml.
"""


class Shell:
    def __init__(self, root: Path):
        self.root = root
        self.sup = Supervisor(root)
        self.orch = Orchestrator(root, self.sup)
        self._active: dict[str, dict] = {}  # run_id -> {name, seen, session_id}
        self._active_lock = threading.Lock()
        self._stop = threading.Event()
        self._verbose = False  # quiet by default: hide the internal status feed
        # Who is "thinking" right now (name -> in-flight count), shown live in the toolbar.
        self._activity: dict[str, int] = {}
        self._activity_lock = threading.Lock()
        self._spin = 0
        # Rolling chat history with the chief of staff (user goals + chief replies).
        self._chief_history: list[dict] = []
        self._chief_history_max = 8  # keep the last ~4 exchanges
        self._quips_cache: dict[str, list[str]] = {}  # name -> in-character "thinking" lines

        # Telegram bridge: talk to the chief of staff from your phone. Creds persist
        # in runtime/telegram.json and are pushed into the env for the bridge.
        self._tg_creds = self._load_tg_creds()
        if self._tg_creds.get("token"):
            os.environ.setdefault("TELEGRAM_BOT_TOKEN", self._tg_creds["token"])
        if self._tg_creds.get("chat_id"):
            os.environ.setdefault("TELEGRAM_CHAT_ID", self._tg_creds["chat_id"])
        self.telegram = TelegramBridge(self.orch, output_dir=paths.drafts_dir(root))

    # -- telegram creds (persisted in runtime/telegram.json) ------------------
    def _tg_creds_path(self) -> Path:
        return paths.runtime_dir(self.root) / "telegram.json"

    def _load_tg_creds(self) -> dict:
        f = self._tg_creds_path()
        if f.exists():
            try:
                return json.loads(f.read_text())
            except (ValueError, OSError):
                pass
        return {}

    def _save_tg_creds(self) -> None:
        f = self._tg_creds_path()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(self._tg_creds, indent=2))

    # -- helpers -------------------------------------------------------------
    def _reports(self):
        return registry.list_reports(self.root)

    def _report_names(self):
        return {s.name for s in self._reports()}

    def _speaker(self, name: str, label: str | None = None) -> None:
        """Print a speaker's plain (color-free) 8-bit avatar with their name tag."""
        face = art.avatar(name, color=False)
        print()
        for i, row in enumerate(face):
            print("  " + row + (f"   {label or name} ▸" if i == 2 else ""))

    def _print_final(self, name: str, data: dict) -> None:
        self._speaker(name)
        render.markdown(data.get("output_text", ""), indent=4)
        u = data.get("usage", {})
        cost = pricing.estimate_cost(data.get("model", ""), u.get("input_tokens", 0), u.get("output_tokens", 0))
        print(f"    · session {data.get('session_id', '?')} · {u.get('iterations', '?')} turns "
              f"· {u.get('tool_calls', 0)} tools · ~{pricing.fmt(cost)}\n")

    # -- live monitor for direct sends ---------------------------------------
    def _monitor(self) -> None:
        while not self._stop.is_set():
            with self._active_lock:
                items = list(self._active.items())
            for run_id, info in items:
                res = self.sup.get_run(info["name"], run_id)
                if not res["ok"]:
                    continue
                run = res["data"]
                events = run.get("events", [])
                for ev in events[info["seen"]:]:
                    k = ev["kind"]
                    if k == "done":
                        continue
                    if self._verbose or k in _SIGNAL_KINDS:
                        print(f"    {info['name']} {_ICONS.get(k, '·')} {ev['text']}")
                info["seen"] = len(events)
                if run["status"] in ("done", "error"):
                    self._deactivate(info["name"])
                    if run.get("result"):
                        self._print_final(info["name"], run["result"])
                    with self._active_lock:
                        self._active.pop(run_id, None)
            self._stop.wait(0.7)

    def _track(self, name: str, run_id: str, session_id: str) -> None:
        with self._active_lock:
            self._active[run_id] = {"name": name, "seen": 0, "session_id": session_id}

    # -- live "who's thinking" activity (shown in the toolbar) ----------------
    def _activate(self, name: str) -> None:
        with self._activity_lock:
            self._activity[name] = self._activity.get(name, 0) + 1

    def _deactivate(self, name: str) -> None:
        with self._activity_lock:
            if self._activity.get(name, 0) <= 1:
                self._activity.pop(name, None)
            else:
                self._activity[name] -= 1

    def _active_speakers(self) -> list[str]:
        with self._activity_lock:
            names = [n for n, c in self._activity.items() if c > 0]
        return sorted(names, key=lambda n: (n != "chief", n))

    def _agent_quips(self, name: str) -> list[str]:
        if name not in self._quips_cache:
            spec = registry.get_report(self.root, name)
            self._quips_cache[name] = list(spec.quips) if spec else []
        return self._quips_cache[name]

    # -- commands ------------------------------------------------------------
    def _print_ps(self) -> None:
        reports = self._reports()
        if not reports:
            print(f"no staff found under {paths.staff_dir(self.root)}")
            return
        print(f"{'PM':<12}{'STATUS':<8}{'PORT':<8}{'FOCUS'}")
        for spec in reports:
            st = self.sup.status(spec.name)
            status = "in" if st["running"] else "out"
            port = str(st["port"]) if st["port"] else "-"
            print(f"{spec.name:<12}{status:<8}{port:<8}{spec.focus or '-'}")

    def cmd_team(self, args=None) -> None:
        reports = self._reports()
        if not reports:
            print("no staff yet. add one with /hire <name>.")
            return
        snap = {p["name"]: p for p in board.team_snapshot(self.root)}
        namew = max(8, max(len(s.name) for s in reports))
        print(f"\n  Your team — {len(reports)} PMs")
        for spec in reports:
            pm = snap.get(spec.name, {})
            opn = sum(pm.get("counts", {}).values())
            dot = "●" if self.sup.is_running(spec.name) else "○"
            print(f"  {dot} {spec.name:<{namew}}  {spec.focus or 'no focus set':<26}{opn:>2} open")
        print()

    def cmd_board(self, args=None) -> None:
        print("\n" + board.render_team_board(self.root) + "\n")

    def cmd_brief(self, args=None) -> None:
        from staffgent.common.brief import Brief

        brief_path = paths.brief_path(self.root)
        text = Brief(brief_path).read().strip()
        if not text:
            print(f"product brief is empty — it fills in as the Chief of Staff curates "
                  f"{brief_path.name} from your discussions (or edit that file directly).")
            return
        print()
        render.markdown(text, indent=2)
        print()

    def cmd_pm(self, args) -> None:
        if not args:
            print("usage: /pm <name>")
            return
        name = args[0]
        if name not in self._report_names():
            print(f"no such PM: {name}")
            return
        led = Ledger(paths.ledger_path(self.root, name))
        spec = registry.get_report(self.root, name)
        items = led.items()
        running = "in" if self.sup.is_running(name) else "out"
        print(f"\n  ┌─ {name}  ·  {spec.focus or 'no focus set'}  ·  {len(items)} open  ·  {running}")
        print(render_board(items, show_empty=True))
        drafts = [it for it in items if it.get("draft")]
        if drafts:
            print("\n  📄 Drafts")
            for it in drafts:
                print(f"        {it['id']:<4} {it['draft']}")
        todos = led.todos()
        if todos:
            print("\n  ☐ To-dos")
            print(render_todos(todos))
        noted = [it for it in items if it.get("notes")]
        if noted:
            print("\n  Latest notes")
            for it in noted:
                print(f"        {it['id']:<4} {it['notes'][-1]}")
        print()

    def cmd_todos(self, args) -> None:
        if args:
            name = args[0]
            if name not in self._report_names():
                print(f"no such PM: {name}")
                return
            print(f"\n  {name} — to-dos")
            print(render_todos(Ledger(paths.ledger_path(self.root, name)).todos()))
            print()
            return
        printed = False
        for spec in self._reports():
            todos = Ledger(paths.ledger_path(self.root, spec.name)).todos()
            if todos:
                print(f"\n  {spec.name}")
                print(render_todos(todos))
                printed = True
        print("\nno open to-dos." if not printed else "")

    def cmd_due(self, args) -> None:
        print("\n" + board.render_due(self.root) + "\n")

    def cmd_drafts(self, args) -> None:
        ddir = paths.drafts_dir(self.root)
        who = args[0] if args else None
        roots = [ddir / who] if who else ([ddir] if ddir.exists() else [])
        files = []
        for r in roots:
            if r.exists():
                files += sorted(p for p in r.rglob("*.md"))
        if not files:
            print("no drafts yet." + (f" ({who} hasn't drafted anything)" if who else ""))
            return
        print("\nDrafts:")
        for p in files:
            print(f"  {p.relative_to(self.root)}")
        print()

    def cmd_send(self, args) -> None:
        if len(args) < 2:
            print('usage: /send <name> "<message>" [--wait]')
            return
        name, rest = args[0], list(args[1:])
        wait = "--wait" in rest
        if wait:
            rest.remove("--wait")
        self._dispatch_to_pm(name, " ".join(rest), wait)

    def _dispatch_to_pm(self, name: str, message: str, wait: bool = False) -> None:
        if name not in self._report_names():
            print(f"no such PM: {name} (try /team)")
            return
        if not self.sup.is_running(name):
            print(self.sup.start(name)["message"])
        result = self.sup.send(name, message, wait=wait)
        if not result["ok"]:
            print(result["message"])
            return
        data = result["data"]
        if wait:
            self._print_final(name, data.get("result", data))
            return
        self._track(name, data["run_id"], data["session_id"])
        self._activate(name)
        if self._verbose:
            print(f"→ {name} run {data['run_id']} started; streaming below.")
        else:
            print(f"→ {name} is on it…")

    def cmd_show(self, args) -> None:
        if not args:
            print("usage: /show <path>   e.g. /show drafts/alex/onboarding-prd.md")
            return
        p = (self.root / args[0]).resolve()
        if not str(p).startswith(str(self.root.resolve())) or not p.is_file():
            print(f"no such file: {args[0]}")
            return
        print()
        render.markdown(p.read_text(), indent=2)
        print()

    def cmd_verbose(self, args) -> None:
        if args and args[0].lower() in ("on", "off"):
            self._verbose = args[0].lower() == "on"
        else:
            self._verbose = not self._verbose
        print(f"detail mode: {'on — full step-by-step feed' if self._verbose else 'off — curated feedback only'}")

    def cmd_status(self, args) -> None:
        with self._active_lock:
            items = list(self._active.items())
        if not items:
            print("no in-flight runs.")
            return
        print(f"{'RUN':<16}{'PM':<12}EVENTS")
        for run_id, info in items:
            print(f"{run_id:<16}{info['name']:<12}{info['seen']}")

    def cmd_runs(self, args) -> None:
        if not args:
            print("usage: /runs <name>")
            return
        res = self.sup.list_runs(args[0])
        if not res["ok"]:
            print(res["message"])
            return
        runs = res["data"]["runs"]
        if not runs:
            print("(no runs yet)")
            return
        print(f"{'RUN':<16}{'STATUS':<10}{'EV':<5}PROMPT")
        for r in runs:
            print(f"{r['run_id']:<16}{r['status']:<10}{r['events']:<5}{r['prompt']}")

    def cmd_logs(self, args) -> None:
        if not args:
            print("usage: /logs <name> [n]")
            return
        n = int(args[1]) if len(args) > 1 and args[1].isdigit() else 40
        print(self.sup.tail_log(args[0], n))

    def cmd_hire(self, args) -> None:
        if not args:
            print("usage: /hire <name> [focus words…]")
            return
        name = args[0].lower()
        if not name.isidentifier():
            print("name must be a simple word (letters/digits/underscore).")
            return
        cfg = registry.config_path(self.root, name)
        if cfg.is_file():
            print(f"{name} already exists.")
            return
        focus = " ".join(args[1:])
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(PM_TEMPLATE.format(name=name, focus=focus))
        print(f"hired {name}" + (f" (focus: {focus})" if focus else "") +
              f". edit {cfg.relative_to(self.root)} to tune. `/in {name}` to bring them in.")

    def cmd_reset(self, args) -> None:
        target = (args[0] if args else "chief").lower()
        if target == "chief":
            self._chief_history.clear()
            print("chief conversation reset — next message starts a fresh thread.")
        elif target == "all":
            self._chief_history.clear()
            for spec in self._reports():
                self.sup.reset_session(spec.name)
            print("reset the chief and every PM's thread (ledgers & saved history kept).")
        elif target in self._report_names():
            self.sup.reset_session(target)
            print(f"{target}'s conversation reset — fresh thread next message (ledger kept).")
        else:
            print("usage: /reset [chief | all | <pm>]")

    def cmd_cancel(self, args) -> None:
        if not args:
            print("usage: /cancel <name>   (stop a PM's current task; keeps the process & memory)")
            return
        name = args[0]
        if name not in self._report_names():
            print(f"no such PM: {name}")
            return
        res = self.sup.cancel(name)
        if not res["ok"]:
            print(res["message"])
            return
        n = res["data"].get("cancelled", 0)
        print(f"asked {name} to stop — {n} task(s) halting at the next step."
              if n else f"{name} has nothing running.")

    def cmd_in(self, args) -> None:
        print(self.sup.start(args[0])["message"] if args else "usage: /in <name>")

    def cmd_out(self, args) -> None:
        print(self.sup.stop(args[0])["message"] if args else "usage: /out <name>")

    def cmd_restart(self, args) -> None:
        print(self.sup.restart(args[0])["message"] if args else "usage: /restart <name>")

    def cmd_chief(self, goal: str) -> None:
        """Hand a message to the Chief of Staff (runs in the background)."""
        goal = goal.strip()
        if not goal:
            return
        icons = {"think": "🧭", "say": "🧭", "step": "  …", "delegate": "  →",
                 "subevent": "      ·", "reply": "  ✓", "error": "  ✗"}

        def work():
            def emit(kind, text):
                if kind == "active":
                    self._activate(text)
                elif kind == "idle":
                    self._deactivate(text)
                elif kind == "subevent":
                    # per-PM low-level events: only in detail mode
                    if self._verbose:
                        print(f"{icons.get(kind, '  ·')} {' '.join((text or '').split())}")
                else:
                    # narrative (thinking / delegating / replies) — always streamed
                    print(f"{icons.get(kind, '  ·')} {' '.join((text or '').split())}")
            print(f"🧭 chief of staff: {goal}")
            self._activate("chief")
            try:
                final = self.orch.run(goal, emit, history=list(self._chief_history))
            finally:
                self._deactivate("chief")
            if final:
                print("\n  🧭 chief of staff ▸")
                render.markdown(final, indent=4)
                print(f"    · ≈ {pricing.fmt(self.orch.last_cost)} for this (chief + PMs)\n")
                self._chief_history.append({"role": "user", "content": goal})
                self._chief_history.append({"role": "assistant", "content": final})
                self._chief_history[:] = self._chief_history[-self._chief_history_max:]

        threading.Thread(target=work, daemon=True).start()

    def cmd_telegram(self, args) -> None:
        """Configure the Telegram bridge — drive the chief of staff from your phone."""
        sub = args[0].lower() if args else "show"
        if sub == "token":
            if len(args) < 2:
                print("usage: /telegram token <bot-token>   (get one from @BotFather)")
                return
            self._tg_creds["token"] = args[1]
            self._save_tg_creds()
            os.environ["TELEGRAM_BOT_TOKEN"] = args[1]
            self.telegram.reload()
            print("✓ telegram bot token saved.")
            if not self._tg_creds.get("chat_id"):
                print("  now message your bot once from Telegram, then run: /telegram chatid")
        elif sub in ("chat", "chatid"):
            cid = None
            if sub == "chat" and len(args) >= 2:
                cid = args[1]
            else:  # auto-detect from the latest message to the bot
                token = self._tg_creds.get("token") or os.environ.get("TELEGRAM_BOT_TOKEN")
                if not token:
                    print("set the token first: /telegram token <token>")
                    return
                cid = TelegramBridge.detect_chat_id(token)
                if not cid:
                    print("no recent message found — open Telegram, message your bot, then retry.")
                    return
            self._tg_creds["chat_id"] = cid
            self._save_tg_creds()
            os.environ["TELEGRAM_CHAT_ID"] = cid
            self.telegram.reload()
            self.telegram.start()
            print(f"✓ telegram chat id {cid} saved — bridge is on.")
        elif sub == "test":
            self.telegram.reload()
            if not self.telegram.available():
                print("telegram not configured — set token and chatid first.")
                return
            self.telegram.send("✅ Staffgent test message")
            print("test message sent.")
        elif sub in ("on", "start"):
            self.telegram.reload()
            if not self.telegram.available():
                print("telegram not configured — set token and chatid first.")
                return
            self.telegram.start()
            print("telegram bridge on.")
        elif sub == "off":
            self._tg_creds = {}
            self._save_tg_creds()
            os.environ.pop("TELEGRAM_BOT_TOKEN", None)
            os.environ.pop("TELEGRAM_CHAT_ID", None)
            self.telegram.stop()
            print("telegram disabled (token + chat id cleared).")
        else:
            tok = "set" if (self._tg_creds.get("token") or os.environ.get("TELEGRAM_BOT_TOKEN")) else "NOT set"
            cid = self._tg_creds.get("chat_id") or os.environ.get("TELEGRAM_CHAT_ID") or "NOT set"
            state = "on" if self.telegram.is_running() else "off"
            print(f"telegram: token {tok} · chat id {cid} · bridge {state}")
            print("  /telegram token <t>  ·  /telegram chatid (auto)  ·  "
                  "/telegram test  ·  /telegram off")

    # -- dispatch ------------------------------------------------------------
    def _suggestions(self) -> list[str]:
        """A few example prompts to spark ideas — tailored to the current roster."""
        names = [s.name for s in self._reports()]
        if not names:
            return ["staffgent demo   (seed a sample team)",
                    "staffgent init   (set up your own product & staff)"]
        n0 = names[0]
        ideas = [
            f"{n0}, let's explore a new idea — scope it and log it to your roadmap",
            "what is the whole team working on this week?",
            "ask everyone for a status update",
            f"/pm {n0}        see {n0}'s full ledger",
            "/board          team dashboard by stage",
        ]
        if len(names) > 1:
            ideas.insert(1, f"{names[1]}, what's blocked and what do you need from me?")
        return ideas

    def _print_suggestions(self) -> None:
        print("\n  ✨ Try one of these (just type — no slash needed for the first few):")
        for s in self._suggestions():
            print(f"       • {s}")
        print("     …or /help for all commands.\n")

    def dispatch(self, line: str) -> bool:
        line = line.strip()
        if not line:
            self._print_suggestions()
            return True
        if line.lower() in ("quit", "exit", "q"):
            return self._quit()
        if line.lower() in ("help", "?"):
            print(HELP)
            return True
        if not line.startswith("/"):
            self.cmd_chief(line)
            return True

        body = line[1:].strip()
        if not body:
            return True
        first = body.split()[0].lower()

        if first in ("quit", "exit", "q"):
            return self._quit()
        if first in ("help", "?"):
            print(HELP)
            return True

        # /<pm-name> <message> — message a PM directly.
        if first in self._report_names():
            self._dispatch_to_pm(first, body[len(first):].strip())
            return True

        try:
            parts = shlex.split(body)
        except ValueError as exc:
            print(f"parse error: {exc}")
            return True
        cmd, args = parts[0].lower(), parts[1:]
        handlers = {
            "team": lambda a: self.cmd_team(), "roster": lambda a: self.cmd_team(),
            "faces": lambda a: self.cmd_faces(), "avatars": lambda a: self.cmd_faces(),
            "board": lambda a: self.cmd_board(),
            "brief": self.cmd_brief,
            "pm": self.cmd_pm, "drafts": self.cmd_drafts, "show": self.cmd_show,
            "todos": self.cmd_todos, "due": self.cmd_due, "agenda": self.cmd_due,
            "send": self.cmd_send, "status": self.cmd_status,
            "verbose": self.cmd_verbose,
            "runs": self.cmd_runs, "logs": self.cmd_logs,
            "ps": lambda a: self._print_ps(),
            "in": self.cmd_in, "out": self.cmd_out, "restart": self.cmd_restart,
            "start": self.cmd_in, "stop": self.cmd_out,
            "cancel": self.cmd_cancel, "halt": self.cmd_cancel,
            "reset": self.cmd_reset,
            "hire": self.cmd_hire,
            "telegram": self.cmd_telegram, "tg": self.cmd_telegram,
        }
        handler = handlers.get(cmd)
        if handler is None:
            print(f"unknown command: /{cmd} (try /help)")
        else:
            handler(args)
        return True

    def _quit(self) -> bool:
        self._stop.set()
        self.telegram.stop()
        running = self.sup.running_reports()
        if running:
            try:
                ans = input(f"send running PMs out ({', '.join(running)})? [y/N] ").strip().lower()
            except EOFError:
                ans = "n"
            if ans == "y":
                for name in running:
                    print(self.sup.stop(name)["message"])
        print("bye.")
        return False

    def cmd_faces(self, args=None) -> None:
        names = [s.name for s in self._reports()]
        if not names:
            print("no PMs yet — /hire someone.")
            return
        print("\n" + art.roster_strip(names))

    def run(self) -> None:
        print(art.logo())
        reaped = self.sup.reap_orphans()
        if reaped:
            print(f"swept {len(reaped)} orphan PM process(es) from a previous session.")
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("⚠️  ANTHROPIC_API_KEY is not set — the chief of staff and PMs will error.")
            print("    export it, then relaunch.\n")
        print(f"root: {self.root}")
        print("type what you want (the chief of staff routes it). commands start with / — try /team or /help.")
        self.cmd_team()
        if self.telegram.available():
            self.telegram.start()
            print("📲 telegram bridge on — message your bot to run the team from your phone.")
        elif self._tg_creds.get("token") or self._tg_creds.get("chat_id"):
            print("📲 telegram half-configured — finish with /telegram chatid (or /telegram token).")
        self._print_suggestions()

        threading.Thread(target=self._monitor, daemon=True).start()
        prompt_fn = self._make_prompt()
        while True:
            try:
                line = prompt_fn("staffgent> ")
            except (EOFError, KeyboardInterrupt):
                print()
                self._quit()
                break
            if not self.dispatch(line):
                break
        self._stop.set()

    def _make_prompt(self):
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
            from prompt_toolkit.formatted_text import HTML
            from prompt_toolkit.history import FileHistory
            from prompt_toolkit.key_binding import KeyBindings
            from prompt_toolkit.patch_stdout import patch_stdout
            from prompt_toolkit.styles import Style

            style = Style.from_dict({"prompt": "ansigreen bold", "bottom-toolbar": "bg:#10302a #9bd9b0"})

            kb = KeyBindings()

            @kb.add("c-o")
            def _toggle_verbose(event):
                self._verbose = not self._verbose
                event.app.invalidate()  # refresh the toolbar to show the new state

            spin_frames = ["|", "/", "-", "\\"]

            def toolbar():
                self._spin += 1
                active = self._active_speakers()
                if active:
                    # Every active agent shown with its own offset spinner and a rotating
                    # in-character quip (falls back to "thinking"). Long lists wrap.
                    chips = []
                    for i, n in enumerate(active):
                        frame = spin_frames[(self._spin + 2 * i) % len(spin_frames)]
                        quips = self._agent_quips(n)
                        line = quips[(self._spin // 12 + i) % len(quips)] if quips else "thinking"
                        chips.append(f"{n}: {line} [{frame}]")
                    return HTML(" ⏳ " + "     ".join(chips) + " ")
                detail = " · detail ON" if self._verbose else " · detail (^O)"
                key = "" if os.environ.get("ANTHROPIC_API_KEY") else " · ⚠ no API key"
                return HTML(f" Staffgent   plain text → chief of staff   ·   /team  ·  /board  ·  /help{detail}{key} ")

            def placeholder():
                # faded ghost text in the empty prompt — a rotating example to spark ideas
                ideas = [s for s in self._suggestions() if not s.startswith("/")]
                if not ideas:
                    return HTML("")
                ex = ideas[getattr(self, "_ph_idx", 0) % len(ideas)]
                ex = ex.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                return HTML(f'<style fg="#5a7d6a">{ex}</style>')

            hist_path = paths.runtime_dir(self.root) / "history"
            hist_path.parent.mkdir(parents=True, exist_ok=True)
            session = PromptSession(
                history=FileHistory(str(hist_path)),
                auto_suggest=AutoSuggestFromHistory(),
                placeholder=placeholder,
                style=style, bottom_toolbar=toolbar, refresh_interval=0.25,
                key_bindings=kb,
            )

            def fn(_msg=None):
                self._ph_idx = getattr(self, "_ph_idx", 0) + 1  # rotate the ghost example
                with patch_stdout():
                    return session.prompt(HTML("<prompt>staffgent ❯</prompt> "))
            return fn
        except Exception:  # noqa: BLE001
            return input


def _has_staff(root: Path) -> bool:
    sdir = paths.staff_dir(root)
    return sdir.is_dir() and any(
        (child / "agent.yaml").is_file() for child in sdir.iterdir() if child.is_dir()
    )


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0].lower() if argv else ""

    # Setup subcommands don't need an existing team.
    if cmd in ("init", "setup"):
        from staffgent.host import setup

        setup.init(paths.repo_root(), force="--force" in argv or "-f" in argv)
        return
    if cmd == "demo":
        from staffgent.host import setup

        setup.demo(paths.repo_root(), force="--force" in argv or "-f" in argv)
        return
    if cmd in ("-h", "--help", "help"):
        print("staffgent            launch the console\n"
              "staffgent init       set up your product & staff (guided)\n"
              "staffgent demo       seed a sample team to try it out\n"
              "staffgent --help     this help")
        return

    root = paths.repo_root()
    if not _has_staff(root):
        print("No staff configured yet.\n"
              "  • run `staffgent init` to set up your product and staff, or\n"
              "  • run `staffgent demo` to seed a sample team and try it out.")
        sys.exit(1)
    Shell(root).run()


if __name__ == "__main__":
    main()
