from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter

from app.core.config import db_path
from app.tools.rules_engine import evaluate_rules
from app.tools.sql_facts import cash_position, receivables_ageing, stock_cover_days

router = APIRouter(prefix="/api/insights", tags=["insights"])


@router.get("/cashflow")
def cashflow() -> dict:
    db = db_path()
    try:
        cash = cash_position(db_path=db)
    except Exception:
        cash = {}
    try:
        ageing = receivables_ageing(db_path=db)
    except Exception:
        ageing = {}
    trend = []
    try:
        with sqlite3.connect(str(db)) as conn:
            rows = conn.execute("SELECT flow_date, net_cash FROM cash_flows ORDER BY flow_date").fetchall()
            trend = [{"date": r[0], "net_cash": r[1]} for r in rows]
    except Exception:
        pass
    return {"cash_position": cash, "receivables_ageing": ageing, "cashflow_trend": trend}


@router.get("/inventory")
def inventory() -> dict:
    db = db_path()
    items = []
    try:
        with sqlite3.connect(str(db)) as conn:
            conn.row_factory = sqlite3.Row
            if conn.execute("SELECT name FROM sqlite_master WHERE name='items'").fetchone():
                rows = conn.execute("SELECT name, stock_qty, daily_usage, reorder_level, unit FROM items").fetchall()
                for r in rows:
                    try:
                        cover = stock_cover_days(r["name"], db_path=db)
                    except Exception:
                        cover = None
                    items.append({
                        "name": r["name"], "cover_days": cover, "stock_qty": r["stock_qty"],
                        "daily_usage": r["daily_usage"], "reorder_level": r["reorder_level"], "unit": r["unit"],
                    })
    except Exception:
        pass
    return {"items": items}


@router.get("/compliance")
def compliance() -> dict:
    db = db_path()
    with sqlite3.connect(str(db)) as conn:
        conn.row_factory = sqlite3.Row
        has = conn.execute("SELECT name FROM sqlite_master WHERE name='invoices'").fetchone()
        payables = [dict(r) for r in conn.execute("SELECT i.outstanding,i.issue_date,p.category FROM invoices i JOIN parties p ON p.party_id=i.party_id WHERE i.kind='payable'").fetchall()] if has else []
        invoices = [dict(r) for r in conn.execute("SELECT invoice_id,gstin,invoice_no,hsn,tax_amount FROM invoices").fetchall()] if has else []
    return {"rules": evaluate_rules({"as_of": date.today().isoformat(), "payables": payables, "invoices": invoices, "consignments": [], "licences": []})}
