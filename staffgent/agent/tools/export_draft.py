"""`export_draft` — turn a markdown draft into a polished Office file (.docx/.pptx).

A PM authors deliverables in markdown via `start_draft`. This tool converts one of
those drafts into a real binary document your manager can open in Word/PowerPoint,
using pandoc (bundled via the `pypandoc_binary` dependency — no code execution and
no system install). The markdown stays the source of truth; the export sits next to
it under `drafts/<pm>/` and is linked back to the ledger item.

Give it an `item_id` (exports that item's linked draft), an explicit `path` to a
markdown file under `drafts/`, or raw `content`. For `pptx`, each `##` heading
becomes a slide.
"""

from __future__ import annotations

from pathlib import Path

from staffgent.agent.ledger import Ledger

# Office/web formats pandoc produces without LaTeX or any system install.
FORMATS = {"docx": "docx", "pptx": "pptx", "html": "html", "odt": "odt"}

SCHEMA = {
    "name": "export_draft",
    "description": (
        "Export a markdown draft to a polished document (docx, pptx, html, or odt) "
        "your manager can open in Word/PowerPoint. Pass `item_id` to export that "
        "ledger item's linked draft, or `path` to a markdown file under drafts/, or "
        "raw `content`. The markdown remains the editable source of truth. For pptx, "
        "each `##` heading becomes a slide."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "format": {
                "type": "string",
                "enum": sorted(FORMATS),
                "description": "Output format. Default docx.",
            },
            "item_id": {
                "type": "string",
                "description": "Ledger item whose linked draft to export (preferred).",
            },
            "path": {
                "type": "string",
                "description": "Path to a markdown file under drafts/ to export (if no item_id).",
            },
            "content": {
                "type": "string",
                "description": "Raw markdown to export directly (if you have no saved draft).",
            },
            "title": {
                "type": "string",
                "description": "Filename/title to use when exporting raw `content`.",
            },
        },
        "required": [],
    },
}


def _safe_under(root: Path, p: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def handler(ctx, format: str = "docx", item_id: str = "", path: str = "",
            content: str = "", title: str = "") -> str:
    fmt = (format or "docx").lower()
    if fmt not in FORMATS:
        return f"ERROR: unsupported format '{format}'. Choose one of: {', '.join(sorted(FORMATS))}."

    try:
        import pypandoc  # bundled binary via pypandoc_binary
    except ImportError:
        return ("ERROR: document export needs pandoc. Install it with "
                "`pip install pypandoc_binary` (one-time, no system install) and retry.")

    led = Ledger(ctx.ledger_path)
    folder = ctx.output_dir / ctx.agent_name
    folder.mkdir(parents=True, exist_ok=True)

    # -- resolve the source markdown -----------------------------------------
    md_text: str
    stem: str
    src_md: Path | None = None

    if item_id:
        item = led.get(item_id)
        if not item:
            return f"ERROR: no ledger item '{item_id}'."
        draft_rel = item.get("draft")
        if not draft_rel:
            return (f"ERROR: item '{item_id}' has no draft yet — use start_draft first, "
                    f"then export it.")
        src_md = (ctx.root / draft_rel) if not Path(draft_rel).is_absolute() else Path(draft_rel)
    elif path:
        src_md = (ctx.root / path) if not Path(path).is_absolute() else Path(path)
    elif content.strip():
        md_text = content
        stem = _slug(title) if title else "draft"
    else:
        return "ERROR: provide an item_id, a path, or content to export."

    if src_md is not None:
        if not _safe_under(ctx.root, src_md) or not src_md.is_file():
            return f"ERROR: no markdown draft at '{src_md}'."
        md_text = src_md.read_text()
        stem = src_md.stem

    # -- convert --------------------------------------------------------------
    out = folder / f"{stem}.{FORMATS[fmt]}"
    try:
        # Binary formats must go to a file; convert_text then returns "".
        pypandoc.convert_text(md_text, fmt, format="markdown", outputfile=str(out))
    except Exception as exc:  # noqa: BLE001  (pandoc/runtime errors)
        return f"ERROR: export failed: {exc}"

    size = out.stat().st_size
    rel = out.relative_to(ctx.root) if _safe_under(ctx.root, out) else out
    linked = ""
    if item_id:
        led.update(item_id, note=f"exported {fmt}: {rel}")
        linked = f" and noted on {item_id}"
    return f"Exported {fmt.upper()} to {rel} ({size} bytes){linked}."


def _slug(text: str) -> str:
    import re

    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "draft"
