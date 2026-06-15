"""The task ledger — each PM's structured portfolio of work items.

This is the piece a chat transcript can't give you: a queryable, on-disk record of
every item a PM owns and what stage it's in. The PM mutates it through tools
(`log_item`, `update_item`, `close_item`); the host reads it directly to render
the team board. Stored as JSON at `runtime/<pm>/ledger.json`.

Stages model a discovery→delivery funnel:
    backlog → define → prove → ship
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

STAGES = ["backlog", "define", "prove", "ship"]
STAGE_LABELS = {
    "backlog": "Backlog",
    "define": "Define",
    "prove": "Prove",
    "ship": "Ship",
}
# A filling circle that reads as progress toward shipping.
STAGE_GLYPH = {
    "backlog": "○",
    "define": "◔",
    "prove": "◑",
    "ship": "●",
}
STAGE_HELP = (
    "backlog = captured, not started · define = shaping problem & solution · "
    "prove = validating with data/experiments · ship = building & launching"
)


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def normalize_stage(stage: str | None) -> str:
    s = (stage or "").strip().lower()
    return s if s in STAGES else "backlog"


def _norm_release(value: str | None) -> str:
    """Canonicalize a release input using the configured label scheme.

    'r4'/'4'/'R4' -> 'R4', or 'q4'/'4' -> 'Q4', etc. Anything with no number passes
    through trimmed.
    """
    if not value:
        return ""
    from staffgent.common import releases

    return releases.normalize_label(value) or str(value).strip()


def _parse_date(s: str | None) -> datetime.date | None:
    """Strict ISO parse — stored due dates are always ISO, so this is what renderers use."""
    try:
        return datetime.date.fromisoformat((s or "").strip())
    except ValueError:
        return None


_WEEKDAYS = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}


def _resolve_date(s: str | None, today: datetime.date | None = None) -> datetime.date | None:
    """Best-effort resolve a due date the model may pass loosely: ISO, weekday names
    ('Friday', 'next Tue'), 'today'/'tomorrow', or 'Jun 20' / '6/20' style."""
    s = (s or "").strip()
    if not s:
        return None
    today = today or datetime.date.today()
    try:
        return datetime.date.fromisoformat(s)
    except ValueError:
        pass
    low = s.lower().strip().rstrip(".")
    for filler in ("end of day", "by end of day", "eod", "cob", "by "):
        low = low.replace(filler, "").strip()
    if low == "today":
        return today
    if low in ("tomorrow", "tmrw", "tmw"):
        return today + datetime.timedelta(days=1)
    is_next = low.startswith("next ")
    wd = low[5:].strip() if is_next else low.replace("this ", "").strip()
    if wd in _WEEKDAYS:
        delta = (_WEEKDAYS[wd] - today.weekday()) % 7
        if delta == 0 and is_next:
            delta = 7
        return today + datetime.timedelta(days=delta)
    cleaned = low.replace(",", "").strip()
    for fmt in ("%B %d %Y", "%b %d %Y", "%B %d", "%b %d", "%d %B %Y", "%d %b %Y",
                "%d %B", "%d %b", "%m/%d/%Y", "%m/%d", "%Y/%m/%d"):
        for candidate in (cleaned, cleaned.title()):
            try:
                dt = datetime.datetime.strptime(candidate, fmt).date()
            except ValueError:
                continue
            if "%Y" not in fmt:
                dt = dt.replace(year=today.year)
                if dt < today:  # an unqualified past date most likely means next year
                    dt = dt.replace(year=today.year + 1)
            return dt
    return None


def _norm_date(s: str | None) -> str:
    """Normalize a due date to ISO for storage; keep raw text if truly unparseable."""
    d = _resolve_date(s)
    return d.isoformat() if d else (s or "").strip()


class Ledger:
    """Read/write a single PM's ledger file. Cheap to construct; reads on demand."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def _load(self) -> dict:
        if not self.path.exists():
            return {"seq": 0, "tasks": [], "todo_seq": 0, "todos": [], "epic_seq": 0}
        try:
            data = json.loads(self.path.read_text())
            data.setdefault("seq", len(data.get("tasks", [])))
            data.setdefault("tasks", [])
            data.setdefault("todo_seq", len(data.get("todos", [])))
            data.setdefault("todos", [])
            data.setdefault("epic_seq", 0)
            return data
        except (json.JSONDecodeError, OSError):
            return {"seq": 0, "tasks": [], "todo_seq": 0, "todos": [], "epic_seq": 0}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2))

    # -- reads ---------------------------------------------------------------
    def items(self, include_closed: bool = False) -> list[dict]:
        tasks = self._load()["tasks"]
        return [t for t in tasks if include_closed or not t.get("closed")]

    def get(self, task_id: str) -> dict | None:
        for t in self._load()["tasks"]:
            if t["id"] == task_id:
                return t
        return None

    # -- writes --------------------------------------------------------------
    def add(self, title: str, stage: str = "backlog", kind: str = "",
            note: str = "", release: str = "") -> dict:
        data = self._load()
        data["seq"] += 1
        item = {
            "id": f"t{data['seq']}",
            "title": title.strip(),
            "stage": normalize_stage(stage),
            "kind": kind.strip(),
            "release": _norm_release(release),
            "notes": [f"{_now()} · {note.strip()}"] if note.strip() else [],
            "draft": None,
            "closed": False,
            "created": _now(),
            "updated": _now(),
        }
        data["tasks"].append(item)
        self._save(data)
        return item

    def update(
        self,
        task_id: str,
        stage: str | None = None,
        note: str | None = None,
        title: str | None = None,
        draft: str | None = None,
        release: str | None = None,
    ) -> dict | None:
        data = self._load()
        for t in data["tasks"]:
            if t["id"] != task_id:
                continue
            if stage:
                t["stage"] = normalize_stage(stage)
            if title:
                t["title"] = title.strip()
            if draft:
                t["draft"] = draft
            if release:
                t["release"] = _norm_release(release)
            if note and note.strip():
                t.setdefault("notes", []).append(f"{_now()} · {note.strip()}")
            t["updated"] = _now()
            self._save(data)
            return t
        return None

    def close(self, task_id: str, note: str = "") -> dict | None:
        data = self._load()
        for t in data["tasks"]:
            if t["id"] != task_id:
                continue
            t["closed"] = True
            t["updated"] = _now()
            if note and note.strip():
                t.setdefault("notes", []).append(f"{_now()} · closed: {note.strip()}")
            self._save(data)
            return t
        return None

    # -- epics: the delivery work attached to a roadmap item -----------------
    def add_epic(self, task_id: str, title: str, key: str = "", link: str = "",
                 status: str = "", note: str = "") -> tuple[dict | None, dict | None]:
        data = self._load()
        for t in data["tasks"]:
            if t["id"] != task_id:
                continue
            epics = t.setdefault("epics", [])
            data["epic_seq"] += 1
            epic = {
                "id": f"e{data['epic_seq']}",
                "title": title.strip(),
                "key": key.strip(),
                "link": link.strip(),
                "status": status.strip(),
                "primary": not any(e.get("primary") for e in epics),  # first epic is primary
                "created": _now(),
            }
            epics.append(epic)
            if note.strip():
                t.setdefault("notes", []).append(f"{_now()} · epic {epic['id']}: {note.strip()}")
            t["updated"] = _now()
            self._save(data)
            return t, epic
        return None, None

    def update_epic(self, task_id: str, epic_id: str, title: str | None = None,
                    key: str | None = None, link: str | None = None,
                    status: str | None = None, primary: bool | None = None
                    ) -> tuple[dict | None, dict | None]:
        data = self._load()
        for t in data["tasks"]:
            if t["id"] != task_id:
                continue
            for e in t.get("epics", []):
                if e["id"] != epic_id:
                    continue
                if title:
                    e["title"] = title.strip()
                if key:
                    e["key"] = key.strip()
                if link:
                    e["link"] = link.strip()
                if status:
                    e["status"] = status.strip()
                if primary:
                    for other in t["epics"]:
                        other["primary"] = False
                    e["primary"] = True
                t["updated"] = _now()
                self._save(data)
                return t, e
            return t, None
        return None, None

    # -- to-dos: deadline-bearing action items, independent of the roadmap ----
    def todos(self, include_done: bool = False) -> list[dict]:
        return [t for t in self._load()["todos"] if include_done or not t.get("done")]

    def add_todo(self, text: str, due: str = "") -> dict:
        data = self._load()
        data["todo_seq"] += 1
        item = {
            "id": f"d{data['todo_seq']}",
            "text": text.strip(),
            "due": _norm_date(due),
            "done": False,
            "created": _now(),
            "done_at": None,
        }
        data["todos"].append(item)
        self._save(data)
        return item

    def complete_todo(self, todo_id: str) -> dict | None:
        data = self._load()
        for t in data["todos"]:
            if t["id"] == todo_id:
                t["done"] = True
                t["done_at"] = _now()
                self._save(data)
                return t
        return None


def _item_tags(it: dict) -> str:
    tags = []
    if it.get("kind"):
        tags.append(it["kind"])
    rel = it.get("release")
    if rel:
        from staffgent.common import releases

        tags.append(releases.normalize_label(rel) or str(rel))
    return f"  [{' · '.join(tags)}]" if tags else ""


def due_tag(due: str, today: datetime.date | None = None) -> str:
    """A human label for a deadline, flagging overdue / due-soon."""
    d = _parse_date(due)
    if not d:
        return ""
    today = today or datetime.date.today()
    delta = (d - today).days
    if delta < 0:
        return f"  ⚠ overdue ({d.isoformat()})"
    if delta == 0:
        return "  ⏰ due today"
    if delta == 1:
        return "  · due tomorrow"
    if delta <= 7:
        return f"  · due {d.strftime('%a %b %d')}"
    return f"  · due {d.isoformat()}"


def render_todos(todos: list[dict], today: datetime.date | None = None) -> str:
    if not todos:
        return "  (no to-dos)"
    today = today or datetime.date.today()

    def key(t):
        d = _parse_date(t.get("due"))
        return (d is None, d or datetime.date.max)

    lines = []
    for t in sorted(todos, key=key):
        box = "✓" if t.get("done") else "☐"
        lines.append(f"  {box} {t['id']:<4} {t['text']}{due_tag(t.get('due', ''), today)}")
    return "\n".join(lines)


def _epic_lines(epics: list[dict], pad: str = "            ") -> list[str]:
    """Indented '↳' lines for the epics under a roadmap item (a mini table)."""
    lines = []
    for e in epics:
        star = "★ " if e.get("primary") else "  "
        bits = [b for b in (e.get("key"), e.get("status")) if b]
        tail = ("  · " + " · ".join(bits)) if bits else ""
        lines.append(f"{pad}↳ {star}{e['id']} {e['title']}{tail}")
    return lines


def render_board(items: list[dict], show_empty: bool = False) -> str:
    """A stage-grouped view of a PM's open items (used by tools & host).

    show_empty=True renders the full Backlog→Ship pipeline even where a stage has
    no items (a consistent four-row view for `/pm`).
    """
    if not items and not show_empty:
        return "  (no open items)"
    by_stage: dict[str, list[dict]] = {s: [] for s in STAGES}
    for it in items:
        by_stage.setdefault(it.get("stage", "backlog"), []).append(it)
    lines = []
    for stage in STAGES:
        group = by_stage.get(stage, [])
        if not group and not show_empty:
            continue
        lines.append(f"  {STAGE_GLYPH[stage]} {STAGE_LABELS[stage]:<8} {len(group)}")
        for it in group:
            draft = "  📄" if it.get("draft") else ""
            lines.append(f"        {it['id']:<4} {it['title']}{_item_tags(it)}{draft}")
            lines.extend(_epic_lines(it.get("epics", [])))
        if not group and show_empty:
            lines.append("        —")
    return "\n".join(lines)
