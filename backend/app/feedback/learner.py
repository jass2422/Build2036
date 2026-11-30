from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from app.db.models import connect
from app.feedback.capture import ensure_feedback_tables


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def recompute_acceptance_rates(db_path: str | Path) -> dict[str, float]:
    """Recompute acceptance_rate per action type from decisions. Used by planner."""
    with connect(db_path) as conn:
        ensure_feedback_tables(conn)
        rows = conn.execute(
            """
            SELECT a.action_type,
                   SUM(CASE WHEN d.decision IN ('approve','edit') THEN 1 ELSE 0 END) AS accepted,
                   COUNT(*) AS total
            FROM decisions d JOIN actions a ON a.id = d.action_id
            GROUP BY a.action_type
            """
        ).fetchall()
        rates: dict[str, float] = {}
        for r in rows:
            total = int(r["total"] or 0)
            accepted = int(r["accepted"] or 0)
            rates[r["action_type"]] = round(accepted / total, 4) if total else 0.5
        conn.execute(
            "CREATE TABLE IF NOT EXISTS acceptance_rates(action_type TEXT PRIMARY KEY, rate REAL NOT NULL, updated_at TEXT NOT NULL)"
        )
        for action_type, rate in rates.items():
            conn.execute(
                "INSERT INTO acceptance_rates(action_type,rate,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(action_type) DO UPDATE SET rate=excluded.rate, updated_at=excluded.updated_at",
                (action_type, rate, _now()),
            )
        conn.commit()
        return rates


def get_acceptance_rates(db_path: str | Path) -> dict[str, float]:
    with connect(db_path) as conn:
        ensure_feedback_tables(conn)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS acceptance_rates(action_type TEXT PRIMARY KEY, rate REAL NOT NULL, updated_at TEXT NOT NULL)"
        )
        rows = conn.execute("SELECT action_type, rate FROM acceptance_rates").fetchall()
        return {r["action_type"]: float(r["rate"]) for r in rows}


def propose_threshold_changes(db_path: str | Path) -> list[dict[str, Any]]:
    """Propose threshold changes from reject reasons; write to table, do not auto-apply."""
    proposals = []
    with connect(db_path) as conn:
        ensure_feedback_tables(conn)
        rows = conn.execute(
            """
            SELECT a.action_type, d.reason, COUNT(*) as cnt
            FROM decisions d JOIN actions a ON a.id=d.action_id
            WHERE d.decision='reject' AND d.reason IS NOT NULL AND TRIM(d.reason) <> ''
            GROUP BY a.action_type, d.reason
            """
        ).fetchall()
        for r in rows:
            proposal = {
                "action_type": r["action_type"],
                "reason": r["reason"],
                "proposal": f"Review threshold/policy for {r['action_type']}: repeated reject reason '{r['reason']}' ({r['cnt']}x)",
                "status": "proposed",
            }
            conn.execute(
                "INSERT INTO threshold_proposals(id,action_type,reason,proposal,status,created_at) VALUES(?,?,?,?,?,?)",
                (str(uuid.uuid4()), proposal["action_type"], proposal["reason"], proposal["proposal"], proposal["status"], _now()),
            )
            proposals.append(proposal)
        conn.commit()
    return proposals


def compute_edit_distance(original: str | None, edited: str | None) -> float:
    orig = original or ""
    edt = edited or ""
    if not orig and not edt:
        return 0.0
    ratio = SequenceMatcher(None, orig, edt).ratio()
    return round(1.0 - ratio, 4)


def record_edit_distance(action_id: str, action_type: str, original: str | None, edited: str | None, db_path: str | Path, conn: sqlite3.Connection | None = None) -> float:
    dist = compute_edit_distance(original, edited)
    if conn is not None:
        ensure_feedback_tables(conn)
        conn.execute(
            "INSERT INTO learning_metrics(id,metric_type,key,value,details_json,created_at) VALUES(?,?,?,?,?,?)",
            (str(uuid.uuid4()), "edit_distance", action_type, dist, json.dumps({"action_id": action_id}), _now()),
        )
        return dist
    with connect(db_path) as c:
        ensure_feedback_tables(c)
        c.execute(
            "INSERT INTO learning_metrics(id,metric_type,key,value,details_json,created_at) VALUES(?,?,?,?,?,?)",
            (str(uuid.uuid4()), "edit_distance", action_type, dist, json.dumps({"action_id": action_id}), _now()),
        )
        c.commit()
    return dist


def forecast_error_trend(db_path: str | Path) -> dict[str, Any]:
    """Compute forecast error trend from recorded outcomes/metrics if present."""
    with connect(db_path) as conn:
        ensure_feedback_tables(conn)
        rows = conn.execute(
            "SELECT value, created_at FROM learning_metrics WHERE metric_type='forecast_error' ORDER BY created_at ASC"
        ).fetchall()
        vals = [float(r["value"]) for r in rows]
        if len(vals) < 2:
            trend = "insufficient_data"
            delta = 0.0
        else:
            delta = round(vals[-1] - vals[0], 4)
            trend = "improving" if delta < 0 else "worsening" if delta > 0 else "flat"
        result = {"trend": trend, "delta": delta, "points": len(vals)}
        conn.execute(
            "INSERT INTO learning_metrics(id,metric_type,key,value,details_json,created_at) VALUES(?,?,?,?,?,?)",
            (str(uuid.uuid4()), "forecast_error_trend", "global", delta, json.dumps(result), _now()),
        )
        conn.commit()
        return result


def learn_from_decisions(db_path: str | Path, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    if conn is not None:
        rates = recompute_acceptance_rates_with_conn(conn)
        proposals = propose_threshold_changes_with_conn(conn)
        trend = forecast_error_trend_with_conn(conn)
        return {"acceptance_rates": rates, "threshold_proposals": proposals, "forecast_error_trend": trend}
    rates = recompute_acceptance_rates(db_path)
    proposals = propose_threshold_changes(db_path)
    trend = forecast_error_trend(db_path)
    return {"acceptance_rates": rates, "threshold_proposals": proposals, "forecast_error_trend": trend}


def recompute_acceptance_rates_with_conn(conn: sqlite3.Connection) -> dict[str, float]:
    ensure_feedback_tables(conn)
    rows = conn.execute(
        """SELECT a.action_type,
                  SUM(CASE WHEN d.decision IN ('approve','edit') THEN 1 ELSE 0 END) AS accepted,
                  COUNT(*) AS total
           FROM decisions d JOIN actions a ON a.id = d.action_id
           GROUP BY a.action_type"""
    ).fetchall()
    rates: dict[str, float] = {}
    for r in rows:
        total = int(r["total"] or 0); accepted = int(r["accepted"] or 0)
        rates[r["action_type"]] = round(accepted / total, 4) if total else 0.5
    conn.execute("CREATE TABLE IF NOT EXISTS acceptance_rates(action_type TEXT PRIMARY KEY, rate REAL NOT NULL, updated_at TEXT NOT NULL)")
    for action_type, rate in rates.items():
        conn.execute("INSERT INTO acceptance_rates(action_type,rate,updated_at) VALUES(?,?,?) ON CONFLICT(action_type) DO UPDATE SET rate=excluded.rate, updated_at=excluded.updated_at", (action_type, rate, _now()))
    return rates


def propose_threshold_changes_with_conn(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    ensure_feedback_tables(conn)
    rows = conn.execute("""SELECT a.action_type, d.reason, COUNT(*) as cnt FROM decisions d JOIN actions a ON a.id=d.action_id WHERE d.decision='reject' AND d.reason IS NOT NULL AND TRIM(d.reason) <> '' GROUP BY a.action_type, d.reason""").fetchall()
    proposals = []
    for r in rows:
        proposal = {"action_type": r["action_type"], "reason": r["reason"], "proposal": f"Review threshold/policy for {r['action_type']}: repeated reject reason '{r['reason']}' ({r['cnt']}x)", "status": "proposed"}
        conn.execute("INSERT INTO threshold_proposals(id,action_type,reason,proposal,status,created_at) VALUES(?,?,?,?,?,?)", (str(uuid.uuid4()), proposal["action_type"], proposal["reason"], proposal["proposal"], proposal["status"], _now()))
        proposals.append(proposal)
    return proposals


def forecast_error_trend_with_conn(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_feedback_tables(conn)
    rows = conn.execute("SELECT value, created_at FROM learning_metrics WHERE metric_type='forecast_error' ORDER BY created_at ASC").fetchall()
    vals = [float(r["value"]) for r in rows]
    if len(vals) < 2:
        trend, delta = "insufficient_data", 0.0
    else:
        delta = round(vals[-1] - vals[0], 4)
        trend = "improving" if delta < 0 else "worsening" if delta > 0 else "flat"
    result = {"trend": trend, "delta": delta, "points": len(vals)}
    conn.execute("INSERT INTO learning_metrics(id,metric_type,key,value,details_json,created_at) VALUES(?,?,?,?,?,?)", (str(uuid.uuid4()), "forecast_error_trend", "global", delta, json.dumps(result), _now()))
    return result
