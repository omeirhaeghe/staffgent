"""Load a staff member's declarative spec from `staff/<name>/agent.yaml`.

Every staff member is a *variation of the same template*: they share one operating
manual (injected by the loop) and the same toolset. A spec only carries what makes
this person specific — their name, focus area, model, and which skills they carry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

# The default toolset every PM carries (the loop falls back to this when a spec
# doesn't list its own).
DEFAULT_TOOLS = [
    "log_item",
    "update_item",
    "list_items",
    "close_item",
    "add_epic",
    "update_epic",
    "add_todo",
    "complete_todo",
    "scrub_backlog",
    "start_draft",
    "export_draft",
    "web_search",
    "load_skill",
]
DEFAULT_SKILLS = [
    "press-release",
    "prd-writing",
    "kpi-definition",
    "yearly-kpi",
    "user-stories",
    "golden-tests",
    "weekly-update",
    "backlog-scrub",
]


@dataclass
class AgentSpec:
    """A declarative PM definition."""

    name: str
    model: str = "claude-sonnet-4-6"
    role: str = ""  # job specialty on the software team, e.g. "Growth PM", "Platform PM"
    focus: str = ""  # area of ownership; helps the chief of staff route work (defaults to role)
    description: str = ""  # one line for the roster; defaults to the focus
    # A short personal blurb — colors the PM's voice in replies AND seeds runtime quips.
    profile: str = ""
    # Playful, in-character "thinking" status lines shown in the toolbar while they work.
    quips: list[str] = field(default_factory=list)
    # Optional extra persona text appended to the shared PM operating manual.
    system_prompt: str = ""
    tools: list[str] = field(default_factory=lambda: list(DEFAULT_TOOLS))
    skills: list[str] = field(default_factory=lambda: list(DEFAULT_SKILLS))
    max_tokens: int = 4096
    # Linear integration (optional): this person's own OAuth token for Linear's MCP
    # server (so issues are attributed to them) and the team they write to.
    linear_token: str = ""
    linear_team: str = ""

    @classmethod
    def from_yaml(cls, path: Path) -> "AgentSpec":
        data = yaml.safe_load(path.read_text()) or {}
        data.setdefault("name", path.parent.name)
        if not data.get("model"):
            from staffgent.config import load

            data["model"] = load().models.staff
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"{path}: unknown keys in agent.yaml: {sorted(unknown)}")
        spec = cls(**data)
        if not spec.focus:
            spec.focus = spec.role  # focus defaults to the role
        if not spec.description:
            spec.description = spec.focus or spec.role or "Product manager"
        return spec
