from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

AS_OF = date(2026, 11, 29)


def _days_ago(days: int) -> str:
    return (AS_OF - timedelta(days=days)).isoformat()


def _days_ahead(days: int) -> str:
    return (AS_OF + timedelta(days=days)).isoformat()


SCHEMA = """
CREATE TABLE parties (
    party_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL
);
CREATE TABLE invoices (
    invoice_id TEXT PRIMARY KEY,
    party_id TEXT,
    kind TEXT NOT NULL,
    amount REAL NOT NULL,
    issue_date TEXT NOT NULL,
    due_date TEXT,
    outstanding REAL NOT NULL,
    gstin TEXT,
    invoice_no TEXT,
    hsn TEXT,
    taxable_value REAL,
    tax_amount REAL
);
CREATE TABLE items (
    item_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    stock_qty REAL NOT NULL,
    daily_usage REAL NOT NULL,
    unit_cost REAL NOT NULL
);
CREATE TABLE cash_accounts (
    account_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    balance REAL NOT NULL
);
CREATE TABLE purchases (
    purchase_id TEXT PRIMARY KEY,
    item_name TEXT,
    unit_price REAL NOT NULL,
    quantity REAL NOT NULL,
    purchase_date TEXT
);
CREATE TABLE cash_flows (
    flow_date TEXT PRIMARY KEY,
    net_cash REAL NOT NULL
);
"""


@pytest.fixture()
def demo_db(tmp_path: Path) -> Path:
    db = tmp_path / "demo.db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA)

    conn.executemany(
        "INSERT INTO parties (party_id, name, category) VALUES (?, ?, ?)",
        [
            ("P1", "Indore Packaging Works", "micro"),
            ("P2", "Malwa Traders", "small"),
            ("P3", "Narmada Foods", "medium"),
            ("C1", "Retail customers", "large"),
        ],
    )
    conn.executemany(
        """
        INSERT INTO invoices
        (invoice_id, party_id, kind, amount, issue_date, due_date, outstanding,
         gstin, invoice_no, hsn, taxable_value, tax_amount)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("PAY-1", "P1", "payable", 120000, _days_ago(60), _days_ago(15), 120000,
             "23AAAAA0000A1Z5", "PKG-001", "4819", 101695, 18305),
            ("PAY-2", "P2", "payable", 60000, _days_ago(20), _days_ahead(25), 60000,
             "23BBBBB0000B1Z5", "MAL-114", "1006", 50847, 9153),
            ("PAY-3", "P3", "payable", 90000, _days_ago(90), _days_ago(45), 90000,
             "23CCCCC0000C1Z5", "NAR-221", "2106", 76271, 13729),
            ("PAY-4", "P2", "payable", 40000, _days_ago(50), _days_ago(5), 0,
             "23BBBBB0000B1Z5", "MAL-108", "1006", 33898, 6102),
            ("REC-1", "C1", "receivable", 50000, _days_ago(10), _days_ahead(20), 50000,
             None, "INV-9001", None, 42373, 7627),
            ("REC-2", "C1", "receivable", 30000, _days_ago(45), _days_ahead(15), 30000,
             None, "INV-9002", None, 25424, 4576),
            ("REC-3", "C1", "receivable", 20000, _days_ago(75), _days_ago(15), 20000,
             None, "INV-9003", None, 16949, 3051),
            ("REC-4", "C1", "receivable", 15000, _days_ago(120), _days_ago(60), 15000,
             None, "INV-9004", None, 12712, 2288),
        ],
    )
    conn.executemany(
        "INSERT INTO items (item_id, name, stock_qty, daily_usage, unit_cost) VALUES (?, ?, ?, ?, ?)",
        [
            ("I1", "Namkeen Mix", 300, 20, 40),
            ("I2", "Edible Oil", 50, 0, 150),
        ],
    )
    conn.executemany(
        "INSERT INTO cash_accounts (account_id, name, balance) VALUES (?, ?, ?)",
        [
            ("CASH-1", "Current Account", 250000),
            ("CASH-2", "Cash Box", 15000),
        ],
    )

    purchases = [
        (f"PUR-{i:02d}", "Namkeen Mix", 40.0 + (i % 3), 100.0 + (i % 5), _days_ago(40 - i))
        for i in range(1, 14)
    ]
    purchases.append(("PUR-PRICE", "Namkeen Mix", 900.0, 100.0, _days_ago(2)))
    purchases.append(("PUR-QTY", "Namkeen Mix", 40.0, 5000.0, _days_ago(1)))
    conn.executemany(
        "INSERT INTO purchases (purchase_id, item_name, unit_price, quantity, purchase_date) VALUES (?, ?, ?, ?, ?)",
        purchases,
    )

    flows = [
        (_days_ago(44 - i), 10000.0 + ((i * 137) % 900) - 300.0)
        for i in range(45)
    ]
    conn.executemany(
        "INSERT INTO cash_flows (flow_date, net_cash) VALUES (?, ?)", flows
    )

    conn.commit()
    conn.close()
    return db


@pytest.fixture()
def demo_facts() -> dict:
    return {
        "as_of": AS_OF,
        "year_end": date(2027, 3, 31),
        "payables": [
            {"party": "Indore Packaging Works", "category": "micro", "outstanding": 120000,
             "issue_date": _days_ago(60)},
            {"party": "Malwa Traders", "category": "small", "outstanding": 60000,
             "issue_date": _days_ago(20)},
            {"party": "Narmada Foods", "category": "medium", "outstanding": 90000,
             "issue_date": _days_ago(90)},
            {"party": "Malwa Traders", "category": "small", "outstanding": 0,
             "issue_date": _days_ago(50)},
        ],
        "invoices": [
            {"invoice_id": "GST-1", "gstin": "23AAAAA0000A1Z5", "invoice_no": "A-1",
             "hsn": "4819", "tax_amount": 18305},
            {"invoice_id": "GST-2", "gstin": "23BBBBB0000B1Z5", "invoice_no": "A-2",
             "hsn": None, "tax_amount": 9153},
            {"invoice_id": "GST-3", "gstin": None, "invoice_no": "A-3",
             "hsn": "1006", "tax_amount": 0},
        ],
        "consignments": [
            {"consignment_id": "EW-1", "value": 85000, "eway_bill_present": False,
             "movement_date": _days_ahead(1)},
            {"consignment_id": "EW-2", "value": 30000, "eway_bill_present": False,
             "movement_date": _days_ahead(2)},
            {"consignment_id": "EW-3", "value": 90000, "eway_bill_present": True,
             "movement_date": _days_ahead(3)},
        ],
        "licences": [
            {"name": "FSSAI Central Licence", "expiry_date": _days_ahead(12)},
            {"name": "FSSAI Godown Licence", "expiry_date": _days_ahead(200)},
        ],
    }
