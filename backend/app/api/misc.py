from __future__ import annotations

from fastapi import APIRouter

from app.api import service
from app.api.schemas import ChatBody

router = APIRouter(tags=["misc"])


@router.get("/api/metrics")
def metrics() -> dict:
    return service.metrics()


@router.get("/api/reports/weekly")
def weekly() -> dict:
    return service.weekly_report()


@router.post("/api/chat")
def chat(body: ChatBody) -> dict:
    return service.chat(body.message, body.session_id, body.lang)
