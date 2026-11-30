from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.actions import router as actions_router
from app.api.audit import router as audit_router
from app.api.feedback import router as feedback_router
from app.api.ingest import router as ingest_router
from app.api.insights import router as insights_router
from app.api.intake import router as intake_router
from app.api.misc import router as misc_router
from app.api.runs import router as runs_router
from app.core.config import db_path
from app.db.seed import seed_demo_db

app = FastAPI(title="VyaparOS")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:5174", "http://127.0.0.1:5174"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    db = db_path()
    try:
        import sqlite3
        need = True
        if db.exists():
            with sqlite3.connect(str(db)) as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                if "invoices" in tables and "items" in tables:
                    inv = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
                    itm = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
                    need = (inv == 0 or itm == 0)
        if need:
            seed_demo_db(db)
    except Exception:
        pass

for r in [ingest_router, intake_router, runs_router, insights_router, actions_router, audit_router, feedback_router, misc_router]:
    app.include_router(r)
