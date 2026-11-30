from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api import service
from app.api.schemas import IntakeConfirmBody

router = APIRouter(prefix="/api/intake", tags=["intake"])


@router.get("/review")
def review() -> list[dict]:
    return service.intake_review()


@router.post("/{id}/confirm")
def confirm(id: str, body: IntakeConfirmBody | None = None) -> dict:
    try:
        return service.intake_confirm(id)
    except KeyError:
        raise HTTPException(status_code=404, detail="intake item not found")
