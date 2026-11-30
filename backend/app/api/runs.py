from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.api import service
from app.api.schemas import RunCreate

router = APIRouter(prefix="/api/runs", tags=["runs"])


@router.post("")
def create_run(body: RunCreate) -> dict:
    return service.create_run(body.model_dump())


@router.get("/{id}/stream")
async def stream_run(id: str):
    async def events():
        try:
            run = service.get_run(id)
        except KeyError:
            yield f"event: error\ndata: {json.dumps({'error': 'not found'})}\n\n"
            return
        state = run.get("state", {})
        for ev in state.get("events", []):
            yield f"event: step\ndata: {json.dumps({'run_id': id, **ev}, default=str)}\n\n"
            await asyncio.sleep(0)
        yield f"event: done\ndata: {json.dumps({'run_id': id, 'status': run.get('status'), 'brain': state.get('brain', {})}, default=str)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
