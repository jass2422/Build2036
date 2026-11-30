from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.agents.intake import process_excel, process_file, process_voice_transcript
from app.agents.orchestrator import resume, start_run
from app.core.config import db_path as default_db_path
from app.db.models import connect, dump_json, load_json
from app.feedback.capture import record_outcome as capture_outcome
from app.feedback.metrics import get_metrics as feedback_metrics
from app.support.assistant import answer as support_answer
from app.tools.rules_engine import evaluate_rules
from app.tools.sql_facts import cash_position, receivables_ageing, stock_cover_days


def _db(path: str | Path | None = None) -> Path:
    return Path(path) if path else default_db_path()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_extra_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS intake_queue (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, source_file TEXT, raw_text TEXT, extraction_json TEXT,
            confidence REAL, status TEXT NOT NULL, notes TEXT
        );
        CREATE TABLE IF NOT EXISTS outcomes (
            id TEXT PRIMARY KEY, action_id TEXT, outcome TEXT, amount REAL, notes TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chat_messages (
            id TEXT PRIMARY KEY, session_id TEXT, role TEXT, message TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS invoices (
            invoice_id TEXT PRIMARY KEY, party_id TEXT, kind TEXT, amount REAL, issue_date TEXT, due_date TEXT,
            outstanding REAL, gstin TEXT, invoice_no TEXT, hsn TEXT, taxable_value REAL, tax_amount REAL, source TEXT
        );
        """
    )


def save_uploaded_file(filename: str, tmp_path: str, db_path: str | Path | None = None) -> Path:
    from shutil import copy2
    db = _db(db_path)
    dest_dir = db.parent / "app" / "data" / "uploads" if (db.parent / "app").exists() else Path(__file__).resolve().parents[1] / "data" / "uploads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe = Path(filename).name
    dest = dest_dir / f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{safe}"
    copy2(tmp_path, dest)
    return dest


def ingest_document(file_path: str, db_path: str | Path | None = None) -> dict[str, Any]:
    return process_file(file_path, _db(db_path))


def ingest_voice(text: str, db_path: str | Path | None = None) -> dict[str, Any]:
    return process_voice_transcript(text, _db(db_path))


def ingest_excel(file_path: str, db_path: str | Path | None = None) -> dict[str, Any]:
    return process_excel(file_path, _db(db_path))


def intake_review(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with connect(_db(db_path)) as conn:
        ensure_extra_tables(conn)
        rows = conn.execute("SELECT * FROM intake_queue WHERE status='pending_review' ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]


def intake_confirm(item_id: str, db_path: str | Path | None = None) -> dict[str, Any]:
    with connect(_db(db_path)) as conn:
        ensure_extra_tables(conn)
        row = conn.execute("SELECT * FROM intake_queue WHERE id=?", (item_id,)).fetchone()
        if not row:
            raise KeyError(item_id)
        ex = load_json(row["extraction_json"], {})
        inv_id = ex.get("invoice_no") or f"INV-{uuid.uuid4().hex[:8]}"
        conn.execute(
            """INSERT OR REPLACE INTO invoices(invoice_id,party_id,kind,amount,issue_date,due_date,outstanding,gstin,invoice_no,hsn,taxable_value,tax_amount,source)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (inv_id, None, "payable", float(ex.get("amount", 0) or 0), ex.get("date"), None, float(ex.get("amount", 0) or 0), ex.get("gstin"), ex.get("invoice_no", inv_id), None, max(float(ex.get("amount", 0) or 0)-float(ex.get("gst", 0) or 0), 0), float(ex.get("gst", 0) or 0), row["source_file"]),
        )
        conn.execute("UPDATE intake_queue SET status='confirmed' WHERE id=?", (item_id,))
        conn.commit()
        return {"status": "confirmed", "invoice_id": inv_id}


def create_run(payload: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    return start_run(payload, db_path=_db(db_path))


def get_run(run_id: str, db_path: str | Path | None = None) -> dict[str, Any]:
    with connect(_db(db_path)) as conn:
        row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise KeyError(run_id)
        d = dict(row)
        d["state"] = load_json(d.pop("state_json"), {})
        d["actions"] = [dict(r) | {"payload": load_json(r["payload_json"], {})} for r in conn.execute("SELECT * FROM actions WHERE run_id=? ORDER BY priority_score DESC", (run_id,)).fetchall()]
        for a in d["actions"]:
            a.pop("payload_json", None)
        return d


def list_actions(status: str | None = None, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with connect(_db(db_path)) as conn:
        q = "SELECT * FROM actions"
        params: list[Any] = []
        if status:
            q += " WHERE status=?"
            params.append(status)
        q += " ORDER BY priority_score DESC"
        rows = conn.execute(q, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = load_json(d.pop("payload_json", {}), {})
            out.append(d)
        return out


def action_decision(action_id: str, decision: str, edited_text: str | None = None, reason: str | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    with connect(_db(db_path)) as conn:
        row = conn.execute("SELECT run_id FROM actions WHERE id=?", (action_id,)).fetchone()
        if not row:
            raise KeyError(action_id)
        run_id = row["run_id"]
    return resume(run_id, [{"action_id": action_id, "decision": decision, "edited_message": edited_text, "reason": reason}], db_path=_db(db_path))


def audit_llm_call(call_id: str, db_path: str | Path | None = None) -> dict[str, Any]:
    with sqlite3.connect(str(_db(db_path))) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM llm_calls WHERE id=?", (call_id,)).fetchone()
        if not row:
            raise KeyError(call_id)
        return dict(row)


def record_outcome(action_id: str, outcome: str, amount: float | None = None, notes: str | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    return capture_outcome(action_id, outcome, amount, notes, db_path=_db(db_path))


def metrics(db_path: str | Path | None = None) -> dict[str, Any]:
    db = _db(db_path)
    base = feedback_metrics(db)
    with connect(db) as conn:
        ensure_extra_tables(conn)
        def count(sql: str, params: tuple[Any, ...] = ()) -> int:
            return int(conn.execute(sql, params).fetchone()[0])
        base.update({
            "runs": count("SELECT COUNT(*) FROM runs"),
            "actions_pending": count("SELECT COUNT(*) FROM actions WHERE status='pending'"),
            "actions_approved": count("SELECT COUNT(*) FROM actions WHERE status='approved'"),
            "actions_rejected": count("SELECT COUNT(*) FROM actions WHERE status='rejected'"),
            "outcomes": count("SELECT COUNT(*) FROM outcomes"),
        })
    return base


def weekly_report(db_path: str | Path | None = None) -> dict[str, Any]:
    db = _db(db_path)
    try:
        cash = cash_position(db_path=db)
    except Exception:
        cash = {}
    try:
        ageing = receivables_ageing(db_path=db)
    except Exception:
        ageing = {}
    report = {
        "cash_position": cash,
        "receivables_ageing": ageing,
        "compliance": evaluate_rules({"as_of": datetime.now().date().isoformat(), "payables": [], "invoices": [], "consignments": [], "licences": []}),
        "metrics": metrics(db),
    }
    return report


def chat(message: str, session_id: str | None = None, lang: str | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    db = _db(db_path)
    sid = session_id or str(uuid.uuid4())
    result = support_answer(message, db, lang)
    reply = result["reply"]
    with connect(db) as conn:
        ensure_extra_tables(conn)
        conn.execute("INSERT INTO chat_messages(id,session_id,role,message,created_at) VALUES(?,?,?,?,?)", (str(uuid.uuid4()), sid, "user", message, _now()))
        conn.execute("INSERT INTO chat_messages(id,session_id,role,message,created_at) VALUES(?,?,?,?,?)", (str(uuid.uuid4()), sid, "assistant", reply, _now()))
        conn.commit()
    result["session_id"] = sid
    return result
