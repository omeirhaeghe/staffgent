"""The release calendar — fully configurable from `staffgent.toml`.

A team runs on *releases*: numbered milestones that work is targeted at. Staffgent
doesn't assume any particular cadence — you describe yours in the `[release]` block:

    [release]
    cadence = "monthly"           # weekly | monthly | quarterly | <int months> | "2w"
    label   = "R{n}"              # label template; {n} is the release number
    anchor  = "R3:2026-06"        # release N launches in this period (month, or date)
    freeze  = "prior-month-end"   # or an offset before launch: "-14d" / "-2w" / "0d"

Everything here derives from that block. The public surface is stable so the rest of
the app never has to know how a calendar is configured:

    parse(value)          -> release number or None
    label(n)              -> formatted label, e.g. "R4" / "Q4" / "Sprint 4"
    normalize_label(v)    -> canonical label for a fuzzy input ("q4"/"4" -> "Q4")
    info(n)               -> a dict describing release n (launch, freeze, …)
    launch_date(n)        -> the date release n launches
    freeze_date(n)        -> the code-freeze date for release n
    shipping_release()    -> the release launching in the current period
    schedule(count)       -> the current release plus the next count-1
    render_schedule()     -> a text table for prompts/boards

The anchor may still be overridden with the env var `STAFFGENT_RELEASE_ANCHOR`
(handled in `staffgent.config`).
"""

from __future__ import annotations

import datetime
import re

_MONTHS = ["", "January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December"]


# -- config access -----------------------------------------------------------
def _cfg():
    from staffgent.config import load

    return load().release


# -- cadence parsing ---------------------------------------------------------
def _period(cadence: str) -> tuple[str, int]:
    """Resolve a cadence string to (unit, count) where unit is 'month' or 'week'."""
    c = (cadence or "").strip().lower()
    named = {
        "weekly": ("week", 1),
        "biweekly": ("week", 2),
        "fortnightly": ("week", 2),
        "monthly": ("month", 1),
        "quarterly": ("month", 3),
        "yearly": ("month", 12),
        "annual": ("month", 12),
        "annually": ("month", 12),
    }
    if c in named:
        return named[c]
    m = re.match(r"^(\d+)\s*(w|wk|week|weeks|m|mo|month|months)?$", c)
    if m:
        n = max(1, int(m.group(1)))
        unit = "week" if (m.group(2) or "").startswith("w") else "month"
        return unit, n
    return "month", 1  # safe default


# -- anchor parsing ----------------------------------------------------------
def _anchor() -> tuple[int, datetime.date]:
    """(release_number, launch_date) the calendar is pinned to."""
    raw = _cfg().anchor
    m = re.match(r"\s*\D*?(\d+)\s*:\s*(\d{4})-(\d{1,2})(?:-(\d{1,2}))?\s*$", raw or "")
    if not m:
        return 3, datetime.date(2026, 6, 1)
    num = int(m.group(1))
    year, month = int(m.group(2)), int(m.group(3))
    day = int(m.group(4)) if m.group(4) else 1
    try:
        return num, datetime.date(year, month, day)
    except ValueError:
        return 3, datetime.date(2026, 6, 1)


def _add_months(d: datetime.date, months: int) -> datetime.date:
    idx = (d.year * 12 + (d.month - 1)) + months
    y, m = idx // 12, idx % 12 + 1
    # clamp the day to the target month's length (e.g. anchored on the 31st)
    if m == 12:
        first_of_next = datetime.date(y + 1, 1, 1)
    else:
        first_of_next = datetime.date(y, m + 1, 1)
    last = (first_of_next - datetime.timedelta(days=1)).day
    return datetime.date(y, m, min(d.day, last))


# -- the calendar ------------------------------------------------------------
def parse(value) -> int | None:
    """Pull a release number out of 'R4' / 'q4' / 'Sprint 4' / '4' / 4. None if absent."""
    if value is None:
        return None
    if isinstance(value, int):
        return value
    nums = re.findall(r"\d+", str(value))
    return int(nums[-1]) if nums else None


def label(number: int) -> str:
    """Format a release number with the configured label template."""
    tmpl = _cfg().label or "R{n}"
    try:
        return tmpl.format(n=number)
    except (KeyError, IndexError, ValueError):
        return f"R{number}"


def normalize_label(value) -> str:
    """Canonical label for a fuzzy input: 'q4'/'4'/'Q4' -> 'Q4'. Passthrough if no number."""
    n = parse(value)
    if n is None:
        return str(value).strip() if value else ""
    return label(n)


def launch_date(number: int) -> datetime.date:
    """The date release `number` launches."""
    n0, d0 = _anchor()
    unit, count = _period(_cfg().cadence)
    steps = (number - n0) * count
    if unit == "week":
        return d0 + datetime.timedelta(weeks=steps)
    return _add_months(d0, steps)


def launch_month(number: int) -> tuple[int, int]:
    """(year, month) release `number` launches in — kept for month-cadence callers."""
    d = launch_date(number)
    return d.year, d.month


def release_for_date(today: datetime.date | None = None) -> int:
    """The release whose launch period contains `today` (the one shipping now)."""
    today = today or datetime.date.today()
    n0, d0 = _anchor()
    unit, count = _period(_cfg().cadence)
    if unit == "week":
        step = (today - d0).days // (7 * count)
    else:
        months = (today.year * 12 + (today.month - 1)) - (d0.year * 12 + (d0.month - 1))
        step = months // count
    return n0 + step


def shipping_release(today: datetime.date | None = None) -> int:
    return release_for_date(today)


def freeze_date(number: int) -> datetime.date:
    """Code-freeze date for a release, per the configured rule."""
    rule = (_cfg().freeze or "prior-month-end").strip().lower()
    launch = launch_date(number)
    if rule in ("prior-month-end", "prior-month", "month-end", ""):
        first_of_launch = launch.replace(day=1)
        return first_of_launch - datetime.timedelta(days=1)
    m = re.match(r"^-?\s*(\d+)\s*([dw])?$", rule)
    if m:
        amount = int(m.group(1))
        unit = m.group(2) or "d"
        delta = datetime.timedelta(weeks=amount) if unit == "w" else datetime.timedelta(days=amount)
        return launch - delta
    # unknown rule → fall back to prior-month-end
    return launch.replace(day=1) - datetime.timedelta(days=1)


def info(number: int) -> dict:
    d = launch_date(number)
    fz = freeze_date(number)
    return {
        "number": number,
        "label": label(number),
        "launch_year": d.year,
        "launch_month": d.month,
        "launch_month_name": _MONTHS[d.month],
        "launch_date": d.isoformat(),
        "launch": f"{_MONTHS[d.month]} {d.year}",
        "freeze": fz.isoformat(),
        "freeze_human": fz.strftime("%b %d, %Y"),
    }


def schedule(today: datetime.date | None = None, count: int = 5) -> list[dict]:
    """The current release plus the next `count-1`, each with launch + freeze."""
    start = shipping_release(today)
    return [info(start + i) for i in range(count)]


def cadence_human() -> str:
    """A short human phrase for the cadence, used in prompt/board headers."""
    unit, n = _period(_cfg().cadence)
    if unit == "week":
        return "weekly" if n == 1 else f"every {n} weeks"
    return {1: "monthly", 3: "quarterly", 12: "yearly"}.get(n, f"every {n} months")


def freeze_human() -> str:
    """A short human phrase for the freeze rule, used in prompt/board headers."""
    rule = (_cfg().freeze or "prior-month-end").strip().lower()
    if rule.startswith("prior-month") or rule in ("month-end", ""):
        return "code freeze = end of prior month"
    m = re.match(r"^-?\s*(\d+)\s*([dw])?$", rule)
    if m:
        unit = "week(s)" if (m.group(2) or "d") == "w" else "day(s)"
        return f"code freeze = {m.group(1)} {unit} before launch"
    return "code freeze = end of prior month"


def schedule_caption() -> str:
    """e.g. 'monthly; code freeze = end of prior month' — for headers."""
    return f"{cadence_human()}; {freeze_human()}"


def render_schedule(today: datetime.date | None = None, count: int = 5) -> str:
    today = today or datetime.date.today()
    rows = schedule(today, count)
    lines = [f"{'RELEASE':<10}{'LAUNCHES':<18}CODE FREEZE"]
    for r in rows:
        marker = "  ← shipping now" if r["number"] == rows[0]["number"] else (
            "  ← building (freeze next)" if r["number"] == rows[0]["number"] + 1 else "")
        lines.append(f"{r['label']:<10}{r['launch']:<18}{r['freeze_human']}{marker}")
    return "\n".join(lines)
