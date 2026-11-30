from __future__ import annotations

import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.agents.cashflow import run_cashflow
from app.agents.compliance import run_compliance
from app.agents.intake import intake_check
from app.agents.inventory import run_inventory
from app.agents.planner import rank_actions
from app.agents.websearch import maybe_websearch
from app.core.config import db_path as default_db_path
from app.db.models import connect, dump_json, load_json
from app.feedback.capture import capture_decision
from app.feedback.learner import get_acceptance_rates, learn_from_decisions, record_edit_distance


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure(db_path: str | Path) -> sqlite3.Connection:
    return connect(db_path)


AGENT_STEPS = [
    {"step": "intake_check", "agent": "Data Intelligence Agent", "message": "Validating and reading input"},
    {"step": "scope_check", "agent": "Business Analyst Agent", "message": "Scoping business intent"},
    {"step": "cashflow", "agent": "Finance Agent", "message": "Computing cashflow and receivables"},
    {"step": "inventory", "agent": "Inventory Agent", "message": "Checking stock cover and reorder risk"},
    {"step": "compliance", "agent": "Compliance Agent", "message": "Evaluating MSME/GST rules"},
    {"step": "planner", "agent": "Procurement Agent", "message": "Ranking actions and drafting messages"},
    {"step": "awaiting_approval", "agent": "Execution Agent", "message": "Waiting for human approval"},
]


def _emit(conn: sqlite3.Connection, run_id: str, step: str, agent: str, status: str, message: str, state: dict[str, Any]) -> None:
    events = state.setdefault("events", [])
    events.append({"ts": _now(), "step": step, "agent": agent, "status": status, "message": message})
    state["current_agent"] = agent
    state["current_message"] = message
    _save_run(conn, run_id, "running" if status != "done" else state.get("status", "running"), step, state)


def _save_run(conn: sqlite3.Connection, run_id: str, status: str, step: str, state: dict[str, Any]) -> None:
    now = _now()
    conn.execute(
        """INSERT INTO runs(id,created_at,updated_at,status,current_step,state_json)
           VALUES(?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at,status=excluded.status,current_step=excluded.current_step,state_json=excluded.state_json""",
        (run_id, state.get("created_at", now), now, status, step, dump_json(state)),
    )
    conn.commit()


def _load_run(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if not row:
        raise KeyError(run_id)
    return dict(row)


def _action_rows(conn: sqlite3.Connection, run_id: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM actions WHERE run_id=? ORDER BY priority_score DESC", (run_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["payload"] = load_json(d.pop("payload_json", "{}"), {})
        out.append(d)
    return out


def _build_actions(state: dict[str, Any], as_of: date) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    cash = state.get("cashflow", {})
    inv = state.get("inventory", {})
    for payable in cash.get("payables_due_7d", []):
        days = int(payable.get("days_to_legal_limit", 0))
        urgency = 1.0 if days <= 0 else max(0.1, min(1.0, (8 - days) / 7))
        rule = "MSMED 45-day payment limit / Section 43B(h)"
        party = payable.get("party") or payable.get("supplier") or payable.get("invoice_id") or "supplier"
        actions.append({
            "action_type": "pay_supplier",
            "title": f"Pay {party} within 4 days",
            "draft_message": f"Namaste {party}, aapka payment ₹{int(float(payable.get('outstanding',0))):,} 4 din ke andar process kar rahe hain. - Sunita Joshi, VyaparOS",
            "rupee_impact": float(payable.get("outstanding", 0)),
            "urgency": urgency,
            "reason": f"MSME payable due in {days} days to legal limit; paying now avoids 43B(h) risk.",
            "rule_cited": rule,
            "payload": payable,
        })
    for item in inv.get("items", []):
        if item.get("reorder"):
            qty = max(1, int(item["daily_usage"] * 7))
            impact = float(qty) * float(item.get("unit_cost", 0))
            actions.append({
                "action_type": "reorder_stock",
                "title": f"Reorder {item['name']}",
                "draft_message": f"Namaste, {item['name']} ka stock low hai ({item['cover_days']} din). Kripya {qty} unit bhej dein. - Sunita Joshi",
                "rupee_impact": impact,
                "urgency": 0.9,
                "reason": f"{item['name']} cover is {item['cover_days']} days; reorder prevents stockout.",
                "rule_cited": None,
                "payload": item,
            })
    for invc in cash.get("receivables_ageing", {}).get("invoices", []):
        days_out = int(invc.get("days_outstanding", 0))
        if days_out >= 45:
            party = invc.get("party") or invc.get("customer") or "retailer"
            actions.append({
                "action_type": "send_reminder",
                "title": f"Send reminder to {party} ({days_out}-day overdue)",
                "draft_message": f"Namaste {party}, invoice {invc.get('invoice_id')} ka ₹{int(float(invc.get('outstanding',0))):,} {days_out} din se pending hai. Kripya payment karein. Dhanyavaad - Sunita Joshi",
                "rupee_impact": float(invc.get("outstanding", 0)),
                "urgency": min(1.0, days_out / 60),
                "reason": f"Receivable overdue by {days_out} days; reminder improves cash recovery.",
                "rule_cited": None,
                "payload": invc,
            })
    return actions


def _brain_summary(conn: sqlite3.Connection, state: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    tables = ["customers", "suppliers", "items", "invoices", "invoice_lines", "payments", "stock_ledger", "action_history", "compliance_rules"]
    counts = {}
    for t in tables:
        try:
            counts[t] = int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
        except Exception:
            counts[t] = 0
    docs = []
    for key in ["file_path", "file_name", "source_file", "doc_id"]:
        v = payload.get(key)
        if v:
            docs.append(str(v))
    intake = state.get("intake") or {}
    for key in ["file_path", "source_file", "file_name"]:
        v = intake.get(key)
        if v and str(v) not in docs:
            docs.append(str(v))
    return {
        "documents_used": docs,
        "tables_used": [t for t, c in counts.items() if c > 0],
        "record_counts": counts,
        "agents_used": [s["agent"] for s in AGENT_STEPS],
        "note": "Money/date decisions used SQL/Python tools; LLM used only for explanation/drafting through privacy gateway.",
    }


def start_run(payload: dict[str, Any], db_path: str | Path | None = None, as_of: str | None = None) -> dict[str, Any]:
    db = Path(db_path) if db_path else default_db_path()
    as_of_date = date.fromisoformat(as_of) if as_of else date.today()
    run_id = str(uuid.uuid4())
    conn = _ensure(db)
    state: dict[str, Any] = {"run_id": run_id, "created_at": _now(), "payload": payload, "as_of": as_of_date.isoformat(), "events": []}

    _emit(conn, run_id, "intake_check", "Data Intelligence Agent", "running", "Validating and reading input", state)
    state["intake"] = intake_check(payload)
    _emit(conn, run_id, "intake_check", "Data Intelligence Agent", "done", "Input validated", state)
    if not state["intake"]["ok"]:
        state["brain"] = _brain_summary(conn, state, payload)
        _save_run(conn, run_id, "blocked", "intake_check", state)
        conn.close()
        return {"run_id": run_id, "status": "blocked", "state": state, "actions": []}

    _emit(conn, run_id, "scope_check", "Business Analyst Agent", "running", "Scoping business intent", state)
    state["scope"] = {"in_scope": True, "reason": "MSME cash/stock/compliance query"}
    _emit(conn, run_id, "scope_check", "Business Analyst Agent", "done", "Scope confirmed", state)

    _emit(conn, run_id, "cashflow", "Finance Agent", "running", "Computing cashflow and receivables", state)
    state["cashflow"] = run_cashflow(db, as_of=as_of_date.isoformat())
    _emit(conn, run_id, "cashflow", "Finance Agent", "done", "Cashflow analysis ready", state)

    _emit(conn, run_id, "inventory", "Inventory Agent", "running", "Checking stock cover and reorder risk", state)
    state["inventory"] = run_inventory(db)
    _emit(conn, run_id, "inventory", "Inventory Agent", "done", "Inventory analysis ready", state)

    _emit(conn, run_id, "compliance", "Compliance Agent", "running", "Evaluating MSME/GST rules", state)
    state["compliance"] = run_compliance(db, as_of=as_of_date.isoformat())
    _emit(conn, run_id, "compliance", "Compliance Agent", "done", "Compliance analysis ready", state)

    weak = not state["cashflow"].get("payables_due_7d") and not state["inventory"].get("items")
    ws = maybe_websearch(payload.get("text"), weak_retrieval=weak)
    state["websearch"] = ws if isinstance(ws, dict) else {"used": False, "results": [], "note": str(ws)}
    if state["websearch"].get("used"):
        state.setdefault("events", []).append({"ts": _now(), "step": "websearch", "agent": "Data Intelligence Agent", "status": "done", "message": "Web fallback used with citations"})

    _emit(conn, run_id, "planner", "Procurement Agent", "running", "Ranking actions and drafting messages", state)
    acceptance_rates = get_acceptance_rates(db)
    actions = rank_actions(_build_actions(state, as_of_date), acceptance_rates=acceptance_rates)
    for action in actions:
        action_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO actions(id,run_id,action_type,title,draft_message,rupee_impact,urgency,acceptance_rate,priority_score,reason,rule_cited,status,payload_json)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (action_id, run_id, action["action_type"], action["title"], action.get("draft_message"), action["rupee_impact"], action["urgency"], action["acceptance_rate"], action["priority_score"], action["reason"], action.get("rule_cited"), "pending", dump_json(action.get("payload", {}))),
        )
    conn.commit()
    _emit(conn, run_id, "planner", "Procurement Agent", "done", f"{len(actions)} actions ranked", state)

    state["brain"] = _brain_summary(conn, state, payload)
    state["status"] = "awaiting_approval"
    _emit(conn, run_id, "awaiting_approval", "Execution Agent", "done", "Waiting for human approval", state)
    _save_run(conn, run_id, "awaiting_approval", "awaiting_approval", state)
    result_actions = _action_rows(conn, run_id)
    conn.close()
    return {"run_id": run_id, "status": "awaiting_approval", "state": state, "actions": result_actions}


def resume(run_id: str, decisions: list[dict[str, Any]], db_path: str | Path | None = None) -> dict[str, Any]:
    db = Path(db_path) if db_path else default_db_path()
    conn = _ensure(db)
    run = _load_run(conn, run_id)
    state = load_json(run["state_json"], {})
    now = _now()
    for dec in decisions:
        action_id = dec["action_id"]
        decision = dec["decision"]
        edited = dec.get("edited_message")
        reason = dec.get("reason")
        action_row = conn.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone()
        action = dict(action_row) if action_row else {}
        if action_row:
            action["payload"] = load_json(action_row["payload_json"], {})
        conn.execute(
            "INSERT INTO decisions(id,run_id,action_id,decision,edited_message,reason,created_at) VALUES(?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), run_id, action_id, decision, edited, reason, now),
        )
        status = {"approve": "approved", "edit": "edited", "reject": "rejected"}.get(decision, "rejected")
        conn.execute("UPDATE actions SET status=? WHERE id=? AND run_id=?", (status, action_id, run_id))
        if status == "edited":
            record_edit_distance(action_id, action.get("action_type", "unknown"), action.get("draft_message"), edited, db, conn=conn)
        capture_decision(dec, action, db, conn=conn)
        if status in {"approved", "edited"}:
            row = conn.execute("SELECT draft_message, payload_json, action_type FROM actions WHERE id=?", (action_id,)).fetchone()
            msg = edited if status == "edited" and edited else (row["draft_message"] if row else "")
            payload = load_json(row["payload_json"], {}) if row else {}
            recipient = payload.get("party") or payload.get("name")
            conn.execute(
                "INSERT INTO whatsapp_outbox(id,run_id,action_id,recipient,message,status,created_at) VALUES(?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), run_id, action_id, recipient, msg or "", "queued", now),
            )
    conn.commit()
    learning = learn_from_decisions(db, conn=conn)
    state["status"] = "completed"
    state["decisions"] = decisions
    state["learning"] = learning
    _save_run(conn, run_id, "completed", "completed", state)
    actions = _action_rows(conn, run_id)
    outbox = [dict(r) for r in conn.execute("SELECT * FROM whatsapp_outbox WHERE run_id=?", (run_id,)).fetchall()]
    conn.close()
    return {"run_id": run_id, "status": "completed", "actions": actions, "outbox": outbox, "learning": learning}
