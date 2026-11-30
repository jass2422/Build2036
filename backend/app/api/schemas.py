from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class RunCreate(BaseModel):
    text: str = ""
    files: list[str] = Field(default_factory=list)


class DecisionBody(BaseModel):
    decision: Literal["approve", "edit", "reject"]
    edited_text: str | None = None
    reason: str | None = None


class OutcomeBody(BaseModel):
    action_id: str
    outcome: str
    amount: float | None = None
    notes: str | None = None


class ChatBody(BaseModel):
    message: str
    session_id: str | None = None
    lang: Literal["en", "hi"] | None = None


class IntakeConfirmBody(BaseModel):
    notes: str | None = None
