from __future__ import annotations

from pathlib import Path
from typing import Any

from app.db.models import connect
from app.feedback.capture import ensure_feedback_tables


def get_metrics(db_path: str | Path) -> dict[str, Any]:
    with connect(db_path) as conn:
        ensure_feedback_tables(conn)
        def count(sql: str, params: tuple[Any, ...] = ()) -> int:
            row = conn.execute(sql, params).fetchone()
            return int(row[0] if row else 0)

        total_decisions = count("SELECT COUNT(*) FROM decisions")
        approved = count("SELECT COUNT(*) FROM decisions WHERE decision IN ('approve','edit')")
        edited = count("SELECT COUNT(*) FROM decisions WHERE decision='edit'")
        rejected = count("SELECT COUNT(*) FROM decisions WHERE decision='reject'")
        outcomes = count("SELECT COUNT(*) FROM outcomes")
        proposals = count("SELECT COUNT(*) FROM threshold_proposals")

        edit_rows = conn.execute("SELECT AVG(value) as avg_dist FROM learning_metrics WHERE metric_type='edit_distance'").fetchone()
        avg_edit_distance = float(edit_rows["avg_dist"]) if edit_rows and edit_rows["avg_dist"] is not None else 0.0

        trend_row = conn.execute("SELECT details_json FROM learning_metrics WHERE metric_type='forecast_error_trend' ORDER BY created_at DESC LIMIT 1").fetchone()
        forecast_trend = {}
        if trend_row and trend_row["details_json"]:
            import json
            forecast_trend = json.loads(trend_row["details_json"])

        return {
            "total_decisions": total_decisions,
            "acceptance_rate": round(approved / total_decisions, 4) if total_decisions else 0.0,
            "edit_rate": round(edited / total_decisions, 4) if total_decisions else 0.0,
            "reject_rate": round(rejected / total_decisions, 4) if total_decisions else 0.0,
            "outcomes_recorded": outcomes,
            "threshold_proposals": proposals,
            "avg_edit_distance": round(avg_edit_distance, 4),
            "forecast_error_trend": forecast_trend,
        }
