"""The runtime context passed to every tool handler as its first argument."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


def _noop(text: str) -> None:
    return None


@dataclass
class ToolContext:
    root: Path
    workdir: Path
    skills_dir: Path
    allowed_skills: list[str]
    agent_name: str
    # Where the PM writes draft deliverables (gitignored).
    output_dir: Path
    # This PM's structured task ledger.
    ledger_path: Path
    # Optional live-progress channel for long-running tools.
    progress: Callable[[str], None] = field(default=_noop)
