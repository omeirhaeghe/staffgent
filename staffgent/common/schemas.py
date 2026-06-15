"""Pydantic models shared between the agent HTTP API and the host client."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ResponsesRequest(BaseModel):
    """Body of `POST /responses` — send a message to a PM."""

    input: str = Field(..., description="The message to send to the PM agent.")
    session_id: str | None = Field(
        default=None,
        description="Continue an existing conversation. If omitted, a new one is created.",
    )


class HealthResponse(BaseModel):
    """Result of `GET /health`."""

    name: str
    status: str = "ok"
    model: str
    tools: list[str] = Field(default_factory=list)
