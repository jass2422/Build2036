from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def _read_csv(name: str) -> pd.DataFrame:
    p = DATA_DIR / name
    if not p.exists():
        return pd.DataFrame()
    return pd.read_csv(p)


def _to_float(v: Any) -> float:
    try:
        if pd.isna(v):
            return 0.0
    except Exception:
        pass
    try:
        return float(v)
    except Exception:
        return 0.0


def seed_demo_db(db_path: str | Path, as_of: date | None = None) -> Path:
    """Seed DB from CSVs in backend/app/data. Preserves planted scenario semantics."""
    as_of = as_of or date.today()
    db = Path(db_path)
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        """
        DROP TABLE IF EXISTS parties;
        DROP TABLE IF EXISTS invoices;
        DROP TABLE IF EXISTS invoice_lines;
        DROP TABLE IF EXISTS items;
        DROP TABLE IF EXISTS stock_daily;
        DROP TABLE IF EXISTS cash_accounts;
        DROP TABLE IF EXISTS cash_flows;
        DROP TABLE IF EXISTS purchases;
        CREATE TABLE parties(party_id TEXT PRIMARY KEY, name TEXT, phone TEXT, gstin TEXT, category TEXT, party_type TEXT);
        CREATE TABLE invoices(invoice_id TEXT PRIMARY KEY, party_id TEXT, kind TEXT, amount REAL, issue_date TEXT, due_date TEXT, outstanding REAL, gstin TEXT, invoice_no TEXT, hsn TEXT, taxable_value REAL, tax_amount REAL, source TEXT, status TEXT);
        CREATE TABLE invoice_lines(invoice_id TEXT, line_no INTEGER, item_id TEXT, item_name TEXT, qty REAL, unit TEXT, rate REAL, line_amount REAL, gst_rate REAL, anomaly INTEGER);
        CREATE TABLE items(item_id TEXT PRIMARY KEY, name TEXT, category TEXT, supplier_id TEXT, unit TEXT, base_rate REAL, reorder_level REAL, stock_qty REAL, daily_usage REAL);
        CREATE TABLE stock_daily(date TEXT, item_name TEXT, qty_on_hand REAL, qty_sold REAL, qty_received REAL);
        CREATE TABLE cash_accounts(account_id TEXT PRIMARY KEY, name TEXT, balance REAL);
        CREATE TABLE cash_flows(flow_date TEXT PRIMARY KEY, net_cash REAL);
        CREATE TABLE purchases(purchase_id TEXT PRIMARY KEY, item_name TEXT, unit_price REAL, quantity REAL, purchase_date TEXT);
        """
    )

    customers = _read_csv("customers.csv")
    suppliers = _read_csv("suppliers.csv")
    parties = []
    for _, r in customers.iterrows():
        parties.append((r.get("customer_id"), r.get("name"), r.get("phone"), r.get("gstin"), r.get("type"), "customer"))
    for _, r in suppliers.iterrows():
        parties.append((r.get("supplier_id"), r.get("name"), r.get("phone"), r.get("gstin"), r.get("udyam_class"), "supplier"))
    if parties:
        conn.executemany("INSERT OR REPLACE INTO parties VALUES(?,?,?,?,?,?)", parties)

    items = _read_csv("items.csv")
    stock = _read_csv("stock_ledger.csv")
    latest_stock = {}
    usage = {}
    if not stock.empty:
        stock["date"] = pd.to_datetime(stock["date"], errors="coerce")
        for item_id, grp in stock.groupby("item_id"):
            g = grp.sort_values("date")
            latest_stock[item_id] = _to_float(g.iloc[-1].get("closing_qty"))
            usage[item_id] = max(_to_float(g.tail(14)["qty_out"].mean()), 0.0)
    item_rows = []
    for _, r in items.iterrows():
        iid = r.get("item_id")
        item_rows.append((iid, r.get("name"), r.get("kind"), r.get("supplier_id"), r.get("unit"), _to_float(r.get("base_rate")), _to_float(r.get("reorder_level")), latest_stock.get(iid, 0.0), usage.get(iid, 0.0)))
    if item_rows:
        conn.executemany("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?,?,?)", item_rows)

    # stock_daily for sql_facts.stock_cover_days / insights
    sd_rows = []
    if not stock.empty:
        name_map = {r.get("item_id"): r.get("name") for _, r in items.iterrows()} if not items.empty else {}
        for _, r in stock.iterrows():
            d = str(r.get("date"))[:10]
            name = name_map.get(r.get("item_id"), r.get("item_id"))
            sd_rows.append((d, name, _to_float(r.get("closing_qty")), _to_float(r.get("qty_out")), _to_float(r.get("qty_in"))))
    if sd_rows:
        conn.executemany("INSERT INTO stock_daily VALUES(?,?,?,?,?)", sd_rows)

    invoices = _read_csv("invoices.csv")
    inv_rows = []
    for _, r in invoices.iterrows():
        itype = str(r.get("type", "")).lower()
        kind = "receivable" if itype == "sale" else "payable"
        inv_rows.append((r.get("invoice_id"), r.get("party_id"), kind, _to_float(r.get("total") or r.get("amount")), str(r.get("date"))[:10], str(r.get("due_date"))[:10] if pd.notna(r.get("due_date")) else None, _to_float(r.get("amount_outstanding")), None, r.get("invoice_id"), None, _to_float(r.get("amount")), _to_float(r.get("gst_amount")), r.get("source"), r.get("status")))
    if inv_rows:
        conn.executemany("INSERT OR REPLACE INTO invoices VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", inv_rows)

    lines = _read_csv("invoice_lines.csv")
    line_rows = []
    for _, r in lines.iterrows():
        line_rows.append((r.get("invoice_id"), int(_to_float(r.get("line_no"))), r.get("item_id"), r.get("item_name"), _to_float(r.get("qty")), r.get("unit"), _to_float(r.get("rate")), _to_float(r.get("line_amount")), _to_float(r.get("gst_rate_illustrative_pct")), int(bool(r.get("planted_price_anomaly")))))
    if line_rows:
        conn.executemany("INSERT INTO invoice_lines VALUES(?,?,?,?,?,?,?,?,?,?)", line_rows)

    payments = _read_csv("payments.csv")
    cash = 0.0
    if not invoices.empty:
        sale_paid = invoices[invoices["type"] == "sale"]["total"].fillna(0).astype(float) - invoices[invoices["type"] == "sale"]["amount_outstanding"].fillna(0).astype(float)
        purchase_paid = invoices[invoices["type"] == "purchase"]["total"].fillna(0).astype(float) - invoices[invoices["type"] == "purchase"]["amount_outstanding"].fillna(0).astype(float)
        cash = float(sale_paid.sum() - purchase_paid.sum() + 200000)  # synthetic opening balance anchor
    conn.executemany("INSERT OR REPLACE INTO cash_accounts VALUES(?,?,?)", [("MAIN", "Main Account", round(cash, 2))])

    if not payments.empty:
        p = payments.copy()
        p["payment_date"] = pd.to_datetime(p["payment_date"], errors="coerce")
        inv_kind = {r.get("invoice_id"): str(r.get("type")).lower() for _, r in invoices.iterrows()} if not invoices.empty else {}
        p["kind"] = p["invoice_id"].map(inv_kind)
        p["signed"] = p.apply(lambda x: _to_float(x.get("amount_paid")) if x.get("kind") == "sale" else -_to_float(x.get("amount_paid")), axis=1)
        daily = p.groupby(p["payment_date"].dt.date)["signed"].sum().sort_index()
        conn.executemany("INSERT OR REPLACE INTO cash_flows VALUES(?,?)", [(str(k), float(v)) for k, v in daily.items()])

    # purchases for forecast compatibility
    pur_rows = []
    if not invoices.empty:
        pur = invoices[invoices["type"] == "purchase"].copy()
        for i, (_, r) in enumerate(pur.iterrows()):
            pur_rows.append((f"PUR-{i+1}", str(r.get("party_id")), _to_float(r.get("amount")), 1.0, str(r.get("date"))[:10]))
    if pur_rows:
        conn.executemany("INSERT OR REPLACE INTO purchases VALUES(?,?,?,?,?)", pur_rows)

    conn.commit()
    conn.close()
    return db
