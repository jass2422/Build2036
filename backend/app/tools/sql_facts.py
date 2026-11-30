"""SQL/Python facts for money and dates.

Every number returned here comes from SQLite or plain Python. No LLM may be
used to compute amounts, ageing, due dates, stock cover, or cash positions.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y")

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "vyaparos.db"
RULES_PATH = Path(__file__).resolve().parents[1] / "data" / "compliance_rules.json"


def get_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    return Path(os.environ.get("VYAPAROS_DB", DEFAULT_DB_PATH))


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path(db_path)))
    conn.row_factory = sqlite3.Row
    return conn


def _parse_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        return date.today()
    text = str(value).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date: {value!r}")


def _as_of(value: Any) -> date:
    return _parse_date(value) if value is not None else date.today()


def _rows(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    return list(conn.execute(sql, params).fetchall())


def _load_rules(path: str | Path | None = None) -> dict[str, Any]:
    with open(path or RULES_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def _rule_config(rule_id: str) -> dict[str, Any]:
    for rule in _load_rules().get("rules", []):
        if rule.get("id") == rule_id:
            return dict(rule.get("config", {}))
    raise KeyError(f"Rule {rule_id!r} not found in compliance_rules.json")


def _bucket(days: int) -> str:
    if days <= 30:
        return "0-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


def receivables_ageing(
    *, as_of: date | str | None = None, db_path: str | Path | None = None
) -> dict[str, Any]:
    """Return outstanding receivables grouped into ageing buckets."""
    today = _as_of(as_of)
    buckets: dict[str, float] = {"0-30": 0.0, "31-60": 0.0, "61-90": 0.0, "90+": 0.0}
    invoices: list[dict[str, Any]] = []

    with connect(db_path) as conn:
        rows = _rows(
            conn,
            """
            SELECT i.invoice_id, i.amount, i.outstanding, i.issue_date, p.name AS party
            FROM invoices i
            LEFT JOIN parties p ON p.party_id = i.party_id
            WHERE i.kind = 'receivable' AND i.outstanding > 0
            ORDER BY i.issue_date
            """,
        )

    total = 0.0
    for row in rows:
        outstanding = float(row["outstanding"] or 0.0)
        days = max((today - _parse_date(row["issue_date"])).days, 0)
        bucket = _bucket(days)
        buckets[bucket] += outstanding
        total += outstanding
        invoices.append(
            {
                "invoice_id": row["invoice_id"],
                "party": row["party"],
                "amount": float(row["amount"] or 0.0),
                "outstanding": outstanding,
                "days_outstanding": days,
                "bucket": bucket,
            }
        )

    return {"as_of": today.isoformat(), "total": round(total, 2), "buckets": buckets, "invoices": invoices}


def payables_due(
    days_to_legal_limit: int,
    *,
    as_of: date | str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return micro/small payables whose legal payment deadline falls within
    ``days_to_legal_limit`` days (overdue items have a negative remaining count)."""
    today = _as_of(as_of)
    config = _rule_config("MSMED_45_DAY_PAYMENT")
    legal_days = int(config.get("legal_days", 45))
    categories = {str(c).lower() for c in config.get("applies_to_categories", ["micro", "small"])}

    with connect(db_path) as conn:
        rows = _rows(
            conn,
            """
            SELECT i.invoice_id, i.amount, i.outstanding, i.issue_date, i.due_date,
                   p.name AS party, p.category
            FROM invoices i
            JOIN parties p ON p.party_id = i.party_id
            WHERE i.kind = 'payable' AND i.outstanding > 0
            """,
        )

    result: list[dict[str, Any]] = []
    for row in rows:
        if str(row["category"]).lower() not in categories:
            continue
        issue = _parse_date(row["issue_date"])
        legal_deadline = issue + timedelta(days=legal_days)
        days_remaining = (legal_deadline - today).days
        if days_remaining > days_to_legal_limit:
            continue
        result.append(
            {
                "invoice_id": row["invoice_id"],
                "party": row["party"],
                "category": row["category"],
                "amount": float(row["amount"] or 0.0),
                "outstanding": float(row["outstanding"] or 0.0),
                "issue_date": issue.isoformat(),
                "legal_deadline": legal_deadline.isoformat(),
                "days_to_legal_limit": days_remaining,
                "overdue": days_remaining < 0,
            }
        )

    result.sort(key=lambda item: item["days_to_legal_limit"])
    return result


def stock_cover_days(
    item: str, *, db_path: str | Path | None = None
) -> float | None:
    """Return days of stock cover for an item id or name, or ``None`` when
    usage is zero/unknown."""
    if not item:
        raise ValueError("item must be a non-empty item id or name")

    with connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT item_id, name, stock_qty, daily_usage
            FROM items
            WHERE item_id = ? OR lower(name) = lower(?)
            LIMIT 1
            """,
            (item, item),
        ).fetchone()

    if row is None:
        raise KeyError(f"Item {item!r} not found")
    usage = float(row["daily_usage"] or 0.0)
    if usage <= 0:
        return None
    return round(float(row["stock_qty"] or 0.0) / usage, 2)


def cash_position(
    *, as_of: date | str | None = None, db_path: str | Path | None = None
) -> dict[str, Any]:
    """Return current cash plus open receivables and payables."""
    today = _as_of(as_of)
    with connect(db_path) as conn:
        cash = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM cash_accounts").fetchone()[0]
        receivables = conn.execute(
            "SELECT COALESCE(SUM(outstanding), 0) FROM invoices WHERE kind = 'receivable' AND outstanding > 0"
        ).fetchone()[0]
        payables = conn.execute(
            "SELECT COALESCE(SUM(outstanding), 0) FROM invoices WHERE kind = 'payable' AND outstanding > 0"
        ).fetchone()[0]

    cash_balance = float(cash or 0.0)
    receivables_outstanding = float(receivables or 0.0)
    payables_outstanding = float(payables or 0.0)
    return {
        "as_of": today.isoformat(),
        "cash_balance": round(cash_balance, 2),
        "receivables_outstanding": round(receivables_outstanding, 2),
        "payables_outstanding": round(payables_outstanding, 2),
        "net_position": round(cash_balance + receivables_outstanding - payables_outstanding, 2),
    }
