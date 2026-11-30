from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field, ValidationError

from app.core.llm_router import complete
from app.tools.ocr import extract_text


class InvoiceItem(BaseModel):
    name: str = ""
    qty: float = 0
    rate: float = 0
    amount: float = 0


class InvoiceExtraction(BaseModel):
    supplier: str = ""
    gstin: str = ""
    invoice_no: str = ""
    date: str = ""
    items: list[InvoiceItem] = Field(default_factory=list)
    amount: float = 0
    gst: float = 0


EXTRACT_PROMPT = """Extract invoice fields as strict JSON with keys: supplier, gstin, invoice_no, date, items (list of {name,qty,rate,amount}), amount, gst. Use numbers for amount/gst/qty/rate. If unknown use empty string or 0."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS invoices (
            invoice_id TEXT PRIMARY KEY, party_id TEXT, kind TEXT, amount REAL, issue_date TEXT, due_date TEXT,
            outstanding REAL, gstin TEXT, invoice_no TEXT, hsn TEXT, taxable_value REAL, tax_amount REAL, source TEXT
        );
        CREATE TABLE IF NOT EXISTS intake_queue (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, source_file TEXT, raw_text TEXT, extraction_json TEXT,
            confidence REAL, status TEXT NOT NULL, notes TEXT
        );
        """
    )


def _confidence(ex: InvoiceExtraction, raw_text: str) -> float:
    score = 0.0
    checks = [
        bool(ex.supplier),
        bool(ex.invoice_no),
        bool(ex.date),
        ex.amount > 0,
        bool(ex.items),
    ]
    score += sum(1 for c in checks if c) / len(checks) * 0.8
    if ex.gstin:
        score += 0.1
    if ex.gst >= 0 and ex.amount > 0:
        score += 0.1
    # penalize if extraction not grounded
    if ex.supplier and ex.supplier.lower() not in raw_text.lower():
        score -= 0.1
    return max(0.0, min(1.0, round(score, 2)))


def _llm_extract(raw_text: str) -> InvoiceExtraction:
    resp = complete(EXTRACT_PROMPT, {"invoice_text": raw_text}, "intake")
    try:
        start = resp.find("{")
        end = resp.rfind("}")
        payload = json.loads(resp[start : end + 1]) if start != -1 and end != -1 else {}
    except Exception:
        payload = {}
    try:
        return InvoiceExtraction.model_validate(payload)
    except ValidationError:
        # best-effort mapping
        return InvoiceExtraction(
            supplier=str(payload.get("supplier", "")),
            gstin=str(payload.get("gstin", "")),
            invoice_no=str(payload.get("invoice_no", "")),
            date=str(payload.get("date", "")),
            amount=float(payload.get("amount", 0) or 0),
            gst=float(payload.get("gst", 0) or 0),
        )


def _insert_invoice(conn: sqlite3.Connection, ex: InvoiceExtraction, source: str) -> str:
    inv_id = ex.invoice_no or f"INV-{uuid.uuid4().hex[:8]}"
    conn.execute(
        """INSERT OR REPLACE INTO invoices(invoice_id,party_id,kind,amount,issue_date,due_date,outstanding,gstin,invoice_no,hsn,taxable_value,tax_amount,source)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (inv_id, None, "payable", ex.amount, ex.date or None, None, ex.amount, ex.gstin or None, ex.invoice_no or inv_id, None, max(ex.amount - ex.gst, 0), ex.gst, source),
    )
    return inv_id


def _queue(conn: sqlite3.Connection, source_file: str, raw_text: str, ex: InvoiceExtraction, confidence: float, notes: str = "") -> str:
    qid = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO intake_queue(id,created_at,source_file,raw_text,extraction_json,confidence,status,notes) VALUES(?,?,?,?,?,?,?,?)",
        (qid, _now(), source_file, raw_text, ex.model_dump_json(), confidence, "pending_review", notes),
    )
    return qid


def process_file(path: str | Path, db_path: str | Path) -> dict[str, Any]:
    p = Path(path)
    extracted = extract_text(p)
    raw_text = extracted.get("text", "")
    ex = _llm_extract(raw_text)
    conf = _confidence(ex, raw_text)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        _ensure_tables(conn)
        if conf < 0.8:
            qid = _queue(conn, str(p), raw_text, ex, conf, notes=f"low confidence via {extracted.get('method')}")
            conn.commit()
            return {"status": "queued", "queue_id": qid, "confidence": conf, "extraction": ex.model_dump(), "method": extracted.get("method")}
        inv_id = _insert_invoice(conn, ex, str(p))
        conn.commit()
        return {"status": "inserted", "invoice_id": inv_id, "confidence": conf, "extraction": ex.model_dump(), "method": extracted.get("method")}


def process_excel(path: str | Path, db_path: str | Path, column_map: dict[str, str] | None = None) -> dict[str, Any]:
    p = Path(path)
    df = pd.read_excel(p) if p.suffix.lower() in {".xlsx", ".xls"} else pd.read_csv(p)
    cmap = column_map or {}
    def col(name: str, *alts: str) -> str | None:
        for c in [cmap.get(name), name, *alts]:
            if c and c in df.columns:
                return c
        lower = {str(c).lower().strip(): c for c in df.columns}
        for c in [cmap.get(name), name, *alts]:
            if c and c.lower().strip() in lower:
                return lower[c.lower().strip()]
        return None
    cols = {k: col(k, *alts) for k, alts in {
        "supplier": ("vendor", "party", "supplier_name"),
        "gstin": ("gst", "gstin_no"),
        "invoice_no": ("invoice", "invoice_number", "inv_no"),
        "date": ("invoice_date", "date"),
        "amount": ("total", "grand_total", "invoice_amount"),
        "gst": ("tax", "gst_amount", "tax_amount"),
    }.items()}
    results = []
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        _ensure_tables(conn)
        for _, row in df.iterrows():
            payload = {
                "supplier": str(row.get(cols["supplier"], "")) if cols["supplier"] else "",
                "gstin": str(row.get(cols["gstin"], "")) if cols["gstin"] else "",
                "invoice_no": str(row.get(cols["invoice_no"], "")) if cols["invoice_no"] else "",
                "date": str(row.get(cols["date"], "")) if cols["date"] else "",
                "amount": float(row.get(cols["amount"], 0) or 0) if cols["amount"] else 0,
                "gst": float(row.get(cols["gst"], 0) or 0) if cols["gst"] else 0,
                "items": [],
            }
            ex = InvoiceExtraction.model_validate(payload)
            conf = _confidence(ex, json.dumps(payload))
            if conf < 0.8:
                qid = _queue(conn, str(p), json.dumps(payload), ex, conf, notes="excel low confidence")
                results.append({"status": "queued", "queue_id": qid, "confidence": conf})
            else:
                inv_id = _insert_invoice(conn, ex, str(p))
                results.append({"status": "inserted", "invoice_id": inv_id, "confidence": conf})
        conn.commit()
    return {"rows": len(results), "results": results}


def process_voice_transcript(text: str, db_path: str | Path) -> dict[str, Any]:
    ex = _llm_extract(text)
    conf = _confidence(ex, text)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        _ensure_tables(conn)
        if conf < 0.8:
            qid = _queue(conn, "voice_transcript", text, ex, conf, notes="voice transcript")
            conn.commit()
            return {"status": "queued", "queue_id": qid, "confidence": conf, "extraction": ex.model_dump()}
        inv_id = _insert_invoice(conn, ex, "voice_transcript")
        conn.commit()
        return {"status": "inserted", "invoice_id": inv_id, "confidence": conf, "extraction": ex.model_dump()}


def intake_check(payload: dict[str, Any]) -> dict[str, Any]:
    text = str(payload.get("text", "")).strip()
    files = payload.get("files") or []
    return {
        "ok": bool(text or files),
        "message": "Input received" if (text or files) else "No input provided",
        "files": files,
        "text": text,
    }
