"""Filesystem layout helpers.

The "root" is the Staffgent project directory that contains `staff/` (your staff
members) and `skills/`. It is resolved from `STAFFGENT_ROOT` if set, otherwise by
walking up from the current working directory looking for a `staff/` folder (or a
`staffgent.toml`), otherwise the cwd itself.
"""

from __future__ import annotations

import os
from pathlib import Path


def repo_root() -> Path:
    env = os.environ.get("STAFFGENT_ROOT")
    if env:
        return Path(env).resolve()
    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / "staff").is_dir() or (candidate / "staffgent.toml").is_file():
            return candidate
    return cwd


def staff_dir(root: Path) -> Path:
    """Where each staff member's `agent.yaml` lives."""
    return root / "staff"


# Back-compat alias — some internals still say "reports".
def reports_dir(root: Path) -> Path:
    return staff_dir(root)


def skills_dir(root: Path) -> Path:
    return root / "skills"


def runtime_dir(root: Path) -> Path:
    env = os.environ.get("STAFFGENT_RUNTIME_DIR")
    return Path(env).resolve() if env else root / "runtime"


def drafts_dir(root: Path) -> Path:
    """Where staff write the draft deliverables they produce (gitignored)."""
    return root / "drafts"


def project_dir(root: Path) -> Path:
    return root / "project"


def brief_path(root: Path) -> Path:
    """The shared, chief-of-staff-curated product brief everyone reads (source of truth).

    The filename comes from `[product].brief` in `staffgent.toml` (default `product.md`),
    resolved relative to the repo root.
    """
    from staffgent.config import load

    brief = load(root).product.brief or "product.md"
    return root / brief


def report_runtime_dir(root: Path, name: str) -> Path:
    return runtime_dir(root) / name


def ledger_path(root: Path, name: str) -> Path:
    """A staff member's structured task ledger (their portfolio of work items)."""
    return report_runtime_dir(root, name) / "ledger.json"
