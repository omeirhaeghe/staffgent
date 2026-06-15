"""Discover the staff members declared under `staff/`."""

from __future__ import annotations

from pathlib import Path

from staffgent.agent.config import AgentSpec
from staffgent.common import paths


def config_path(root: Path, name: str) -> Path:
    return paths.staff_dir(root) / name / "agent.yaml"


def list_reports(root: Path) -> list[AgentSpec]:
    rdir = paths.staff_dir(root)
    specs: list[AgentSpec] = []
    if not rdir.is_dir():
        return specs
    for child in sorted(rdir.iterdir()):
        cfg = child / "agent.yaml"
        if cfg.is_file():
            try:
                specs.append(AgentSpec.from_yaml(cfg))
            except Exception as exc:  # noqa: BLE001
                print(f"[registry] skipping {cfg}: {exc}")
    return specs


def get_report(root: Path, name: str) -> AgentSpec | None:
    cfg = config_path(root, name)
    return AgentSpec.from_yaml(cfg) if cfg.is_file() else None
