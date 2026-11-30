from __future__ import annotations

from pathlib import Path

from app.agents.intake import process_excel, process_file, process_voice_transcript


def _fake_llm(monkeypatch):
    import app.agents.intake as intake

    def fake_complete(task, context, agent):  # noqa: ANN001
        text = context["invoice_text"]
        # deterministic extraction for synthetic files
        def grab(key):
            key_l = key.lower()
            for line in text.splitlines():
                if line.lower().startswith(key_l + ":") or line.lower().startswith(key_l + " "):
                    return line.split(":", 1)[1].strip() if ":" in line else ""
            return ""
        supplier = grab("Supplier")
        gstin = grab("GSTIN")
        inv = grab("Invoice No")
        date = grab("Date")
        amount = grab("Amount").replace(",", "") or "0"
        gst = grab("GST").replace(",", "") or "0"
        return (
            '{"supplier":"%s","gstin":"%s","invoice_no":"%s","date":"%s",'
            '"items":[{"name":"Item","qty":1,"rate":%s,"amount":%s}],"amount":%s,"gst":%s}'
            % (supplier, gstin, inv, date, amount, amount, amount, gst)
        )

    monkeypatch.setattr(intake, "complete", fake_complete)


def test_synthetic_invoice_files(monkeypatch, tmp_path: Path) -> None:
    _fake_llm(monkeypatch)
    src = Path(__file__).resolve().parents[1] / "app" / "data" / "synthetic_invoices"
    files = sorted(src.glob("invoice_*.*"))
    assert len(files) >= 5
    db = tmp_path / "intake.db"
    statuses = []
    for f in files:
        res = process_file(f, db)
        statuses.append(res["status"])
        assert res["confidence"] >= 0.8
        assert res["extraction"]["invoice_no"].startswith("SYN-")
        assert res["extraction"]["amount"] > 0
    assert statuses.count("inserted") >= 5


def test_excel_and_voice_intake(monkeypatch, tmp_path: Path) -> None:
    _fake_llm(monkeypatch)
    db = tmp_path / "intake.db"
    import pandas as pd

    xlsx = tmp_path / "invoices.xlsx"
    pd.DataFrame([
        {"supplier": "A", "gstin": "23AAAAA0000A1Z5", "invoice_no": "X1", "date": "2026-11-01", "amount": 1000, "gst": 180},
    ]).to_excel(xlsx, index=False)
    res = process_excel(xlsx, db)
    assert res["rows"] == 1
    voice = process_voice_transcript(
        "Supplier: Voice Supplier\nGSTIN: 23BBBBB0000B1Z5\nInvoice No: V1\nDate: 2026-11-02\nAmount: 500\nGST: 90",
        db,
    )
    assert voice["status"] in {"inserted", "queued"}
