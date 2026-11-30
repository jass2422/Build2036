from __future__ import annotations

from fastapi import APIRouter

from app.api import service
from app.api.schemas import OutcomeBody

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


@router.post("/outcome")
def outcome(body: OutcomeBody) -> dict:
    return service.record_outcome(body.action_id, body.outcome, body.amount, body.notes)
