from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile

from app.api import service

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.post("/document")
async def ingest_document(file: UploadFile = File(...)) -> dict:
    import tempfile, os
    suffix = os.path.splitext(file.filename or "upload.bin")[1]
    fd, tmp = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "wb") as f:
        f.write(await file.read())
    saved = service.save_uploaded_file(file.filename or "upload", tmp)
    result = service.ingest_document(str(saved))
    run = service.create_run({"text": f"Process uploaded document {file.filename}", "files": [str(saved)], "file_path": str(saved), "file_name": file.filename})
    result["run_id"] = run["run_id"]
    result["brain"] = run.get("state", {}).get("brain", {})
    result["agents"] = run.get("state", {}).get("events", [])
    return result


@router.post("/voice")
async def ingest_voice(text: str = Form(...)) -> dict:
    result = service.ingest_voice(text)
    run = service.create_run({"text": text, "source": "voice"})
    result["run_id"] = run["run_id"]
    result["brain"] = run.get("state", {}).get("brain", {})
    result["agents"] = run.get("state", {}).get("events", [])
    return result


@router.post("/excel")
async def ingest_excel(file: UploadFile = File(...)) -> dict:
    import tempfile, os
    suffix = os.path.splitext(file.filename or "upload.xlsx")[1]
    fd, tmp = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "wb") as f:
        f.write(await file.read())
    saved = service.save_uploaded_file(file.filename or "upload.xlsx", tmp)
    result = service.ingest_excel(str(saved))
    run = service.create_run({"text": f"Process uploaded excel {file.filename}", "files": [str(saved)], "file_path": str(saved), "file_name": file.filename})
    result["run_id"] = run["run_id"]
    result["brain"] = run.get("state", {}).get("brain", {})
    result["agents"] = run.get("state", {}).get("events", [])
    return result
