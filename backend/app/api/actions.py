from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.api import service
from app.api.schemas import DecisionBody

router = APIRouter(prefix="/api/actions", tags=["actions"])


@router.get("")
def get_actions(status: str | None = Query(default=None)) -> list[dict]:
    return service.list_actions(status=status)


@router.post("/{id}/decision")
def post_decision(id: str, body: DecisionBody) -> dict:
    try:
        return service.action_decision(id, body.decision, body.edited_text, body.reason)
    except KeyError:
        raise HTTPException(status_code=404, detail="action not found")
