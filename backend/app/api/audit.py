from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api import service

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("/llm-calls/{id}")
def llm_call(id: str) -> dict:
    try:
        return service.audit_llm_call(id)
    except KeyError:
        raise HTTPException(status_code=404, detail="llm call not found")
