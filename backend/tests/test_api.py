from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.api.service as service
from app.main import app
from app.db.models import connect


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db = tmp_path / "api.db"
    monkeypatch.setenv("VYAPAROS_DB", str(db))
    # seed minimal data
    with sqlite3.connect(db) as conn:
        conn.executescript(
            """CREATE TABLE items(item_id TEXT, name TEXT, category TEXT, supplier_id TEXT, unit TEXT, base_rate REAL, reorder_level REAL, stock_qty REAL, daily_usage REAL);
               CREATE TABLE stock_daily(date TEXT,item_name TEXT,qty_on_hand REAL,qty_sold REAL,qty_received REAL);
               CREATE TABLE parties(party_id TEXT PRIMARY KEY,name TEXT,phone TEXT,gstin TEXT,category TEXT, party_type TEXT);
               CREATE TABLE invoices(invoice_id TEXT PRIMARY KEY,party_id TEXT,kind TEXT,amount REAL,issue_date TEXT,due_date TEXT,outstanding REAL,gstin TEXT,invoice_no TEXT,hsn TEXT,taxable_value REAL,tax_amount REAL,source TEXT, status TEXT);
               CREATE TABLE invoice_lines(invoice_id TEXT,line_no INTEGER,item_id TEXT,item_name TEXT,qty REAL,unit TEXT,rate REAL,line_amount REAL,gst_rate REAL,anomaly INTEGER);
               CREATE TABLE cash_accounts(account_id TEXT PRIMARY KEY,name TEXT,balance REAL);
               CREATE TABLE cash_flows(flow_date TEXT PRIMARY KEY, net_cash REAL);
               CREATE TABLE purchases(purchase_id TEXT PRIMARY KEY,item_name TEXT,unit_price REAL,quantity REAL,purchase_date TEXT);
               CREATE TABLE llm_calls(id TEXT PRIMARY KEY,provider TEXT,model TEXT,task_type TEXT,agent_name TEXT,masked_prompt TEXT,masked_reply TEXT,created_at TEXT,cache_hit INTEGER);
               INSERT INTO items VALUES('I1','Besan 50kg','staple','S1','kg',100,5,10,2);
               INSERT INTO stock_daily VALUES('2026-11-01','Besan 50kg',10,2,0),('2026-11-02','Besan 50kg',8,2,0);
               INSERT INTO parties VALUES('P1','A','1','GST','MSME','customer');
               INSERT INTO invoices VALUES('I1','P1','receivable',1000,'2026-10-01','2026-10-10',1000,'23AAAAA0000A1Z5','INV1','1234',900,100,'test','open');
               INSERT INTO cash_accounts VALUES('MAIN','Main',10000);
               INSERT INTO llm_calls VALUES('c1','stub','stub','test','test','p','r','2026-11-01',0);
            """
        )
        conn.commit()
    return TestClient(app)


def test_ingest_document(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "inv.txt"
    p.write_text("Supplier: A\nGSTIN: 23AAAAA0000A1Z5\nInvoice No: SYN-1\nDate: 2026-11-01\nAmount: 1000\nGST: 180", encoding="utf-8")
    monkeypatch.setattr("app.agents.intake.complete", lambda *a, **k: '{"supplier":"A","gstin":"23AAAAA0000A1Z5","invoice_no":"SYN-1","date":"2026-11-01","items":[{"name":"I","qty":1,"rate":1000,"amount":1000}],"amount":1000,"gst":180}')
    r = client.post("/api/ingest/document", files={"file": ("inv.txt", p.read_bytes(), "text/plain")})
    assert r.status_code == 200 and r.json()["status"] in {"inserted", "queued"}


def test_ingest_voice_and_excel(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.agents.intake.complete", lambda *a, **k: '{"supplier":"A","gstin":"23AAAAA0000A1Z5","invoice_no":"V1","date":"2026-11-01","items":[],"amount":500,"gst":90}')
    r = client.post("/api/ingest/voice", data={"text": "Supplier: A\nInvoice No: V1\nAmount: 500\nGST: 90"})
    assert r.status_code == 200
    import pandas as pd
    x = tmp_path / "i.xlsx"
    pd.DataFrame([{"supplier":"A","invoice_no":"X1","amount":100,"gst":18,"date":"2026-11-01"}]).to_excel(x, index=False)
    r2 = client.post("/api/ingest/excel", files={"file": ("i.xlsx", x.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r2.status_code == 200 and r2.json()["rows"] == 1


def test_intake_review_and_confirm(client: TestClient, tmp_path: Path) -> None:
    db = Path(client.app is not None and __import__('os').environ['VYAPAROS_DB'])
    with connect(db) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS intake_queue(id TEXT PRIMARY KEY, created_at TEXT, source_file TEXT, raw_text TEXT, extraction_json TEXT, confidence REAL, status TEXT, notes TEXT)")
        conn.execute("INSERT INTO intake_queue VALUES('q1','2026-11-01','f','t',?,0.5,'pending_review',NULL)", (json.dumps({"supplier":"A","gstin":"23AAAAA0000A1Z5","invoice_no":"IQ1","date":"2026-11-01","amount":100,"gst":18}),))
        conn.commit()
    r = client.get("/api/intake/review")
    assert r.status_code == 200 and any(x["id"] == "q1" for x in r.json())
    c = client.post("/api/intake/q1/confirm")
    assert c.status_code == 200 and c.json()["status"] == "confirmed"


def test_runs_create_and_stream(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "create_run", lambda payload, db_path=None: {"run_id": "r1", "status": "awaiting_approval", "state": {"events": [{"agent":"Data Intelligence Agent","step":"intake_check","status":"done","message":"ok"}], "brain": {"tables_used":["items"]}}})
    monkeypatch.setattr(service, "get_run", lambda run_id, db_path=None: {"id": "r1", "status": "awaiting_approval", "state": {"events": [{"agent":"Data Intelligence Agent","step":"intake_check","status":"done","message":"ok"}], "brain": {"tables_used":["items"]}}})
    r = client.post("/api/runs", json={"text": "hello", "files": []})
    assert r.status_code == 200 and r.json()["run_id"] == "r1"
    s = client.get("/api/runs/r1/stream")
    assert s.status_code == 200
    assert "event: step" in s.text and "event: done" in s.text and "brain" in s.text


def test_insights_endpoints(client: TestClient) -> None:
    assert client.get("/api/insights/cashflow").status_code == 200
    assert client.get("/api/insights/inventory").status_code == 200
    assert client.get("/api/insights/compliance").status_code == 200


def test_actions_and_decision(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "list_actions", lambda status=None, db_path=None: [{"id": "a1", "status": status or "pending"}])
    monkeypatch.setattr(service, "action_decision", lambda *a, **k: {"status": "awaiting_approval"})
    assert client.get("/api/actions?status=pending").json()[0]["id"] == "a1"
    r = client.post("/api/actions/a1/decision", json={"decision": "approve"})
    assert r.status_code == 200


def test_audit_feedback_metrics_reports_chat(client: TestClient) -> None:
    assert client.get("/api/audit/llm-calls/c1").status_code == 200
    r = client.post("/api/feedback/outcome", json={"action_id": "a1", "outcome": "paid", "amount": 100})
    assert r.status_code == 200
    assert client.get("/api/metrics").status_code == 200
    assert client.get("/api/reports/weekly").status_code == 200

    c = client.post("/api/chat", json={"message": "cash kitna hai?", "lang": "hi"})
    assert c.status_code == 200
    body = c.json()
    assert body["language"] == "hi"
    assert body["intent"] == "cash"
    assert "₹10,000" in body["reply"]
    assert "₹1,000" in body["reply"]
    assert body["sources"] == ["sql_facts.cash_position"]

    h = client.post("/api/chat", json={"message": "how do I approve actions?", "lang": "en"})
    assert h.status_code == 200
    help_body = h.json()
    assert help_body["language"] == "en"
    assert help_body["intent"] == "actions"
    assert "Approval Inbox" in help_body["reply"]
    assert "actions" in help_body["sources"]
