from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from app.core.llm_router import complete
from app.tools.rules_engine import evaluate_rules


def run_compliance(db_path: str | Path, as_of: str | None = None) -> dict[str, Any]:
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        payables = [dict(r) for r in conn.execute(
            "SELECT i.invoice_id,i.outstanding,i.issue_date,p.category,p.name as party FROM invoices i JOIN parties p ON p.party_id=i.party_id WHERE i.kind='payable'"
        ).fetchall()]
        invoices = [dict(r) for r in conn.execute(
            "SELECT invoice_id,gstin,invoice_no,hsn,tax_amount FROM invoices"
        ).fetchall()]
    facts = {"as_of": as_of, "payables": payables, "invoices": invoices, "consignments": [], "licences": []}
    rules = evaluate_rules(facts)
    safe_rules = [{k: v for k, v in r.items() if k != "party"} for r in rules]
    explanation = complete(
        "Explain compliance risks with rule citations in simple Hindi/English from computed facts only.",
        {"rules": safe_rules},
        "compliance",
    )
    return {"rules": rules, "explanation": explanation}
