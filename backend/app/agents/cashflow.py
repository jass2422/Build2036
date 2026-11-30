from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.llm_router import complete
from app.tools.forecast import forecast_cash_30d
from app.tools.sql_facts import cash_position, payables_due, receivables_ageing


def run_cashflow(db_path: str | Path, as_of: str | None = None) -> dict[str, Any]:
    try:
        forecast = forecast_cash_30d(db_path=db_path)
    except Exception as e:
        forecast = {"method": "unavailable", "horizon": 30, "forecast": [], "projected_total": 0.0, "rmse": None, "mape": None, "error": str(e)}
    facts = {
        "cash_position": cash_position(as_of=as_of, db_path=db_path),
        "receivables_ageing": receivables_ageing(as_of=as_of, db_path=db_path),
        "payables_due_7d": payables_due(7, as_of=as_of, db_path=db_path),
        "forecast_30d": forecast,
    }
    safe_facts = {
        "cash_position": facts["cash_position"],
        "receivables_ageing": facts["receivables_ageing"].get("buckets", facts["receivables_ageing"]),
        "payables_due_7d": [{"invoice_id": p.get("invoice_id"), "outstanding": p.get("outstanding"), "days_to_legal_limit": p.get("days_to_legal_limit"), "category": p.get("category")} for p in facts["payables_due_7d"]],
        "forecast_30d": facts["forecast_30d"],
    }
    explanation = complete(
        "Explain cash risk in simple Hindi/English and draft a short supplier payment message from computed facts only.",
        safe_facts,
        "cashflow",
    )
    facts["explanation"] = explanation
    return facts
