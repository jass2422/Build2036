from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.models import connect


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_feedback_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS outcomes (
            id TEXT PRIMARY KEY, action_id TEXT, outcome TEXT, amount REAL, notes TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS threshold_proposals (
            id TEXT PRIMARY KEY, action_type TEXT, reason TEXT, proposal TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS learning_metrics (
            id TEXT PRIMARY KEY, metric_type TEXT NOT NULL, key TEXT NOT NULL, value REAL, details_json TEXT, created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _chroma_collection(db_path: str | Path):
    try:
        import chromadb

        base = Path(db_path).resolve().parent / "chroma"
        base.mkdir(parents=True, exist_ok=True)
        client = chromadb.PersistentClient(path=str(base))
        return client.get_or_create_collection(name="approved_drafts")
    except Exception:
        return None


def _capture_with_conn(conn: sqlite3.Connection, decision: dict[str, Any], action: dict[str, Any], db_path: str | Path) -> dict[str, Any]:
    ensure_feedback_tables(conn)
    dec = decision.get("decision")
    final_draft = decision.get("edited_message") or action.get("draft_message") or ""
    if dec in {"approve", "edit"} and final_draft.strip():
        col = _chroma_collection(db_path)
        metadata = {
            "action_type": str(action.get("action_type", "unknown")),
            "party_class": str((action.get("payload") or {}).get("category") or (action.get("payload") or {}).get("party_class") or "unknown"),
            "decision": dec,
        }
        doc_id = f"{action.get('id', uuid.uuid4())}:{_now()}"
        if col is not None:
            col.upsert(ids=[doc_id], documents=[final_draft], metadatas=[metadata])
        else:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS approved_drafts_fallback(id TEXT PRIMARY KEY, draft TEXT, metadata_json TEXT, created_at TEXT)",
            )
            conn.execute(
                "INSERT OR REPLACE INTO approved_drafts_fallback(id,draft,metadata_json,created_at) VALUES(?,?,?,?)",
                (doc_id, final_draft, json.dumps(metadata), _now()),
            )
    return {"captured": True, "decision": dec}


def capture_decision(decision: dict[str, Any], action: dict[str, Any], db_path: str | Path, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Store decision and, when approved/edited, add final draft to approved_drafts."""
    if conn is not None:
        return _capture_with_conn(conn, decision, action, db_path)
    with connect(db_path) as c:
        result = _capture_with_conn(c, decision, action, db_path)
        c.commit()
        return result


def retrieve_approved_drafts(query: str, action_type: str | None = None, n: int = 3, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    if not db_path:
        return []
    col = _chroma_collection(db_path)
    where = {"action_type": action_type} if action_type else None
    if col is not None:
        try:
            res = col.query(query_texts=[query or action_type or "draft"], n_results=n, where=where)
            docs = (res.get("documents") or [[]])[0]
            metas = (res.get("metadatas") or [[]])[0]
            return [{"draft": d, "metadata": m} for d, m in zip(docs, metas)]
        except Exception:
            pass
    with connect(db_path) as conn:
        ensure_feedback_tables(conn)
        conn.execute("CREATE TABLE IF NOT EXISTS approved_drafts_fallback(id TEXT PRIMARY KEY, draft TEXT, metadata_json TEXT, created_at TEXT)")
        rows = conn.execute("SELECT draft, metadata_json FROM approved_drafts_fallback ORDER BY created_at DESC LIMIT ?", (n * 5,)).fetchall()
        out = []
        for r in rows:
            meta = json.loads(r["metadata_json"] or "{}")
            if action_type and meta.get("action_type") != action_type:
                continue
            out.append({"draft": r["draft"], "metadata": meta})
            if len(out) >= n:
                break
        return out


def record_outcome(action_id: str, outcome: str, amount: float | None = None, notes: str | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    with connect(db_path) as conn:
        ensure_feedback_tables(conn)
        oid = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO outcomes(id,action_id,outcome,amount,notes,created_at) VALUES(?,?,?,?,?,?)",
            (oid, action_id, outcome, amount, notes, _now()),
        )
        conn.commit()
        return {"id": oid, "status": "recorded"}
