"""The shared product brief — a single markdown file all staff read.

The brief (e.g. `product.md`) is the team's compacted product memory: vision, scope,
releases, and a feature map of who owns what. The Chief of Staff curates it (clean
section upserts, not a raw log); every staff member reads it so they share global
product context.

`upsert_section` replaces a named `## Section` in place (or appends it), which is
what keeps the brief a tidy "minted" view instead of an ever-growing transcript.
"""

from __future__ import annotations

from pathlib import Path


def _title() -> str:
    from staffgent.config import load

    return f"# {load().product.name} — Product Brief"


class Brief:
    def __init__(self, path: Path):
        self.path = Path(path)

    def exists(self) -> bool:
        return self.path.exists()

    def read(self) -> str:
        return self.path.read_text() if self.path.exists() else ""

    def write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text.rstrip() + "\n")

    def sections(self) -> list[str]:
        return [ln[3:].strip() for ln in self.read().splitlines() if ln.startswith("## ")]

    def upsert_section(self, section: str, content: str) -> str:
        """Create or replace the `## section` block. Returns the full new brief."""
        section = section.strip().lstrip("#").strip()
        body = content.strip()
        text = self.read()
        lines = text.splitlines() if text.strip() else [_title()]

        start = None
        for i, ln in enumerate(lines):
            if ln.startswith("## ") and ln[3:].strip().lower() == section.lower():
                start = i
                break

        block = [f"## {section}", "", body, ""]
        if start is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines += block
        else:
            end = len(lines)
            for j in range(start + 1, len(lines)):
                if lines[j].startswith("## "):
                    end = j
                    break
            lines = lines[:start] + block + lines[end:]

        out = "\n".join(lines).rstrip() + "\n"
        self.write(out)
        return out
