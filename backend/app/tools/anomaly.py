"""Purchase anomaly detection with IsolationForest.

Flags unusual purchase prices and quantities. Numeric flags only; the LLM may
explain them but never computes them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

try:
    from sklearn.ensemble import IsolationForest
except ImportError:
    IsolationForest = None

from app.tools.sql_facts import connect


def _load_purchases(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT purchase_id, item_name, unit_price, quantity FROM purchases ORDER BY purchase_id"
        ).fetchall()
    return [dict(row) for row in rows]


def flag_purchase_anomalies(
    purchases: Sequence[dict[str, Any]] | pd.DataFrame | None = None,
    *,
    contamination: float = 0.15,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return per-purchase anomaly flags for unit price and quantity."""
    if not 0.0 < contamination <= 0.5:
        raise ValueError("contamination must be in (0, 0.5]")

    if purchases is None:
        records = _load_purchases(db_path)
    elif isinstance(purchases, pd.DataFrame):
        records = purchases.to_dict("records")
    else:
        records = [dict(item) for item in purchases]

    if len(records) < 2:
        return []

    frame = pd.DataFrame(records)
    for column in ("unit_price", "quantity"):
        if column not in frame.columns:
            raise KeyError(f"purchases missing required column {column!r}")
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["unit_price", "quantity"]).reset_index(drop=True)
    if len(frame) < 2:
        return []

    features = frame[["unit_price", "quantity"]].to_numpy(dtype=float)
    price_median = float(np.median(features[:, 0]))
    quantity_median = float(np.median(features[:, 1]))

    if IsolationForest is None:
        predictions: list[int] = []
        scores: list[float] = []
        for _, row in frame.iterrows():
            reasons: list[str] = []
            if row["unit_price"] > price_median * 2 or row["unit_price"] < price_median * 0.5:
                reasons.append("unit price outlier")
            if row["quantity"] > quantity_median * 2 or row["quantity"] < quantity_median * 0.5:
                reasons.append("quantity outlier")
            predictions.append(-1 if reasons else 1)
            scores.append(0.0)
    else:
        model = IsolationForest(
            n_estimators=200,
            contamination=contamination,
            random_state=42,
        )
        predictions = model.fit_predict(features)
        scores = model.decision_function(features)

    results: list[dict[str, Any]] = []
    for index, row in frame.iterrows():
        is_anomaly = bool(predictions[index] == -1)
        reasons: list[str] = []
        if is_anomaly:
            if row["unit_price"] > price_median * 2:
                reasons.append("unit price far above median")
            elif row["unit_price"] < price_median * 0.5:
                reasons.append("unit price far below median")
            if row["quantity"] > quantity_median * 2:
                reasons.append("quantity far above median")
            elif row["quantity"] < quantity_median * 0.5:
                reasons.append("quantity far below median")
            if not reasons:
                reasons.append("multivariate outlier")
        results.append(
            {
                "purchase_id": row.get("purchase_id"),
                "item_name": row.get("item_name"),
                "unit_price": float(row["unit_price"]),
                "quantity": float(row["quantity"]),
                "is_anomaly": is_anomaly,
                "score": round(float(scores[index]), 4),
                "reason": "; ".join(reasons) if reasons else "",
            }
        )
    return results


detect_anomalies = flag_purchase_anomalies
