"""Terminal markdown rendering.

PM and Chief-of-Staff replies are markdown (KPI tables, PRD sections, user-story
lists). We render them with `rich` into **structured plain text** — real Unicode
tables, headings and bullets, but NO ANSI color codes.

Why no color: these replies are printed from background threads while
prompt_toolkit's input prompt is active. prompt_toolkit's stdout patching mangles
raw ANSI escapes from rich (you'd see `?[1m` litter), whereas plain text prints
cleanly. So we trade color for tables that actually line up everywhere.
"""

from __future__ import annotations

import shutil
import textwrap
from io import StringIO


def looks_like_markdown(text: str) -> bool:
    t = text or ""
    return any(m in t for m in ("|", "#", "- ", "* ", "1.", "```", "**", "> "))


def _render_plain(text: str, width: int) -> str:
    """Use rich to lay out markdown (tables, lists, headings) with no ANSI."""
    from rich.console import Console
    from rich.markdown import Markdown

    buf = StringIO()
    Console(file=buf, force_terminal=False, color_system=None, width=width).print(
        Markdown(text)
    )
    return buf.getvalue().rstrip("\n")


def markdown(text: str, indent: int = 2) -> None:
    """Render `text` as nicely laid-out plain text to the console."""
    text = (text or "").strip()
    if not text:
        return
    pad = " " * indent
    if not looks_like_markdown(text):
        print(textwrap.indent(text, pad))
        return
    try:
        cols = shutil.get_terminal_size((100, 24)).columns
        width = max(40, cols - indent - 1)
        print(textwrap.indent(_render_plain(text, width), pad))
    except Exception:  # noqa: BLE001 — never let rendering break a reply
        print(textwrap.indent(text, pad))
