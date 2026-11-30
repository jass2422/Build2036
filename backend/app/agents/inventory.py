from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from app.core.llm_router import complete
from app.tools.sql_facts import stock_cover_days


def run_inventory(db_path: str | Path) -> dict[str, Any]:
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT item_id, name, stock_qty, daily_usage, base_rate, reorder_level, unit FROM items").fetchall()
    report = []
    for r in rows:
        cover = stock_cover_days(r["name"], db_path=db_path)
        reorder = cover is not None and cover <= 3
        report.append({
            "item_id": r["item_id"],
            "name": r["name"],
            "stock_qty": r["stock_qty"],
            "daily_usage": r["daily_usage"],
            "unit_cost": r["base_rate"],
            "reorder_level": r["reorder_level"],
            "unit": r["unit"],
            "cover_days": cover,
            "reorder": reorder,
        })
    safe_items = [{"name": i.get("name"), "stock_qty": i.get("stock_qty"), "daily_usage": i.get("daily_usage"), "reorder_level": i.get("reorder_level"), "cover_days": i.get("cover_days")} for i in report]
    explanation = complete(
        "Explain stock risk and reorder suggestion from computed facts only.",
        {"items": safe_items},
        "inventory",
    )
    return {"items": report, "explanation": explanation}
