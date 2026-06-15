"""A live dashboard for Staffgent — one dedicated pane per running PM.

Run it in a second terminal alongside the host:

    staffgent-monitor          # or: python -m staffgent.host.monitor

Each running PM gets its own boxed pane that streams ONLY its events (model turns,
tool calls, replies), so PMs working in parallel never interleave. The pane title
shows the PM plus their live stage counts, so it doubles as a board. Polls every
PM's `/runs` endpoint; read-only. Press `q` (or Ctrl-C) to quit.

Falls back to a flat, timestamped feed if prompt_toolkit isn't available or stdout
isn't a TTY.
"""

from __future__ import annotations

import shutil
import sys
import threading
import time
from collections import deque

from staffgent.agent.ledger import STAGES, Ledger
from staffgent.common import paths
from staffgent.host import registry
from staffgent.host.supervisor import Supervisor

_ICONS = {
    "start": "→", "model": "·", "say": "💬", "tool": "🔧", "tool_done": "✓",
    "progress": "✎", "system": "⚙", "error": "✗", "done": "■",
}
_STYLE = {
    "tool": "fg:ansiyellow", "tool_done": "fg:ansigreen", "say": "fg:ansicyan",
    "progress": "fg:ansibrightblack", "system": "fg:ansibrightblack",
    "error": "fg:ansired", "done": "fg:ansigreen", "reply": "fg:ansigreen",
}
PANE_MAX = 200
_STAGE_CODE = {"backlog": "B", "define": "D", "prove": "P", "ship": "S"}


def _line_for(ev: dict) -> tuple[str, str]:
    icon = _ICONS.get(ev["kind"], "·")
    return ev["kind"], f"{icon} {ev['text']}"


def _pm_title(root, name: str) -> str:
    """'alex   4 open · B2 D1 P0 S1' — name plus live stage counts."""
    try:
        items = Ledger(paths.ledger_path(root, name)).items()
    except Exception:  # noqa: BLE001
        items = []
    counts = {s: 0 for s in STAGES}
    for it in items:
        counts[it.get("stage", "backlog")] = counts.get(it.get("stage", "backlog"), 0) + 1
    badge = " ".join(f"{_STAGE_CODE[s]}{counts[s]}" for s in STAGES)
    return f"{name}   {len(items)} open · {badge}"


def run_dashboard(root, sup) -> bool:
    """Per-PM pane TUI. Returns False if prompt_toolkit isn't usable."""
    if not sys.stdout.isatty():
        return False
    try:
        from prompt_toolkit.application import Application
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.layout import DynamicContainer, HSplit, Layout, Window
        from prompt_toolkit.layout.controls import FormattedTextControl
        from prompt_toolkit.widgets import Frame
    except Exception:  # noqa: BLE001
        return False

    panes: dict[str, deque] = {}      # pm -> deque[(kind, text)]
    seen: dict[str, int] = {}          # run_id -> events consumed
    state = {"running": []}            # current running PM names

    def render(name: str):
        lines = list(panes.get(name, []))
        rows = shutil.get_terminal_size((100, 30)).lines
        budget = max(3, (rows - 4) // max(1, len(state["running"])) - 2)
        out = [(_STYLE.get(kind, ""), text + "\n") for kind, text in lines[-budget:]]
        return out or [("fg:ansibrightblack", "(idle)\n")]

    def body():
        names = state["running"]
        if not names:
            return HSplit([Window(FormattedTextControl(
                [("fg:ansibrightblack", "\n  no PMs running — message one in the host shell "
                  "(e.g. /alex …) or ask the chief of staff.\n")]))])
        frames = []
        for name in names:
            frames.append(Frame(
                Window(FormattedTextControl(lambda n=name: render(n)), wrap_lines=True),
                title=_pm_title(root, name),
            ))
        return HSplit(frames)

    header = Window(FormattedTextControl(
        [("bold", " Staffgent monitor "),
         ("fg:ansibrightblack", " — one pane per PM · q to quit")]),
        height=1)

    kb = KeyBindings()

    @kb.add("q")
    @kb.add("c-c")
    def _(event):
        event.app.exit()

    app = Application(
        layout=Layout(HSplit([header, DynamicContainer(body)])),
        key_bindings=kb,
        full_screen=True,
        refresh_interval=0.5,
    )

    stop = threading.Event()

    def poll():
        while not stop.is_set():
            running = []
            for spec in registry.list_reports(root):
                if not sup.is_running(spec.name):
                    continue
                running.append(spec.name)
                panes.setdefault(spec.name, deque(maxlen=PANE_MAX))
                res = sup.list_runs(spec.name)
                if not res["ok"]:
                    continue
                for summary in reversed(res["data"]["runs"]):
                    rid = summary["run_id"]
                    if seen.get(rid, 0) >= summary["events"] and summary["status"] == "running":
                        continue
                    detail = sup.get_run(spec.name, rid)
                    if not detail["ok"]:
                        continue
                    events = detail["data"]["events"]
                    for ev in events[seen.get(rid, 0):]:
                        panes[spec.name].append(_line_for(ev))
                    seen[rid] = len(events)
                    if detail["data"]["status"] in ("done", "error"):
                        out = (detail["data"].get("result") or {}).get("output_text", "")
                        if out and seen.get(rid + "_r") is None:
                            panes[spec.name].append(("reply", f"⇒ {' '.join(out.split())[:300]}"))
                            seen[rid + "_r"] = 1
            state["running"] = running
            app.invalidate()
            stop.wait(0.5)

    threading.Thread(target=poll, daemon=True).start()
    try:
        app.run()
    finally:
        stop.set()
    return True


def _flat_feed(root, sup) -> None:
    """Fallback: a single timestamped stream (non-TTY / no prompt_toolkit)."""
    seen: dict[str, int] = {}
    print("Staffgent monitor (flat feed — Ctrl-C to quit)\n")
    try:
        while True:
            for spec in registry.list_reports(root):
                if not sup.is_running(spec.name):
                    continue
                res = sup.list_runs(spec.name)
                if not res["ok"]:
                    continue
                for summary in reversed(res["data"]["runs"]):
                    rid = summary["run_id"]
                    if seen.get(rid, 0) >= summary["events"] and summary["status"] == "running":
                        continue
                    detail = sup.get_run(spec.name, rid)
                    if not detail["ok"]:
                        continue
                    events = detail["data"]["events"]
                    for ev in events[seen.get(rid, 0):]:
                        icon = _ICONS.get(ev["kind"], "·")
                        print(f"[{time.strftime('%H:%M:%S')}] {spec.name:<10} {icon} {ev['text'][:110]}")
                    seen[rid] = len(events)
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nbye.")


def main() -> None:
    root = paths.repo_root()
    sup = Supervisor(root)
    if not run_dashboard(root, sup):
        _flat_feed(root, sup)


if __name__ == "__main__":
    main()
