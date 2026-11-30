"""Compliance rules engine.

All thresholds live in ``backend/app/data/compliance_rules.json`` (marked
"verify with CA"); none are hardcoded here. The engine evaluates structured
facts and returns citations plus rupee exposure for the owner to review.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from app.tools.sql_facts import RULES_PATH, _parse_date

Evaluator = Callable[[dict[str, Any], dict[str, Any]], tuple[bool, date | None, float]]


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    with open(path or RULES_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def _fact_value(fact: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in fact:
            return fact[key]
    return default


def _category(fact: dict[str, Any]) -> str:
    return str(_fact_value(fact, "category", "party_category", default="")).lower()


def _fiscal_year_end(today: date, month_day: str) -> date:
    month, day = (int(part) for part in month_day.split("-"))
    year = today.year if (today.month, today.day) <= (month, day) else today.year + 1
    return date(year, month, day)


def _next_month_filing_day(today: date, day: int) -> date:
    if today.month == 12:
        year, month = today.year + 1, 1
    else:
        year, month = today.year, today.month + 1
    return date(year, month, day)


def _msmed_payment_delay(
    facts: dict[str, Any], config: dict[str, Any]
) -> tuple[bool, date | None, float]:
    today = _parse_date(facts.get("as_of"))
    legal_days = int(config.get("legal_days", 45))
    categories = {str(c).lower() for c in config.get("applies_to_categories", ["micro", "small"])}
    deadlines: list[date] = []
    exposure = 0.0
    for payable in facts.get("payables", []):
        if _category(payable) not in categories:
            continue
        outstanding = float(payable.get("outstanding", 0.0) or 0.0)
        if outstanding <= 0:
            continue
        deadline = _parse_date(payable.get("issue_date")) + timedelta(days=legal_days)
        if (today - deadline).days > 0:
            deadlines.append(deadline)
            exposure += outstanding
    if not deadlines:
        return False, None, 0.0
    return True, min(deadlines), exposure


def _section_43bh_disallowance(
    facts: dict[str, Any], config: dict[str, Any]
) -> tuple[bool, date | None, float]:
    today = _parse_date(facts.get("as_of"))
    year_end = _parse_date(facts.get("year_end")) if facts.get("year_end") else _fiscal_year_end(
        today, str(config.get("fiscal_year_end_month_day", "03-31"))
    )
    legal_days = int(config.get("legal_days", 45))
    categories = {str(c).lower() for c in config.get("applies_to_categories", ["micro", "small"])}
    exposure = 0.0
    triggered = False
    for payable in facts.get("payables", []):
        if _category(payable) not in categories:
            continue
        outstanding = float(payable.get("outstanding", 0.0) or 0.0)
        if outstanding <= 0:
            continue
        deadline = _parse_date(payable.get("issue_date")) + timedelta(days=legal_days)
        if deadline < year_end:
            triggered = True
            exposure += outstanding
    return (triggered, year_end if triggered else None, exposure)


def _gst_invoice_fields(
    facts: dict[str, Any], config: dict[str, Any]
) -> tuple[bool, date | None, float]:
    today = _parse_date(facts.get("as_of"))
    required = list(config.get("required_fields", ["gstin", "invoice_no", "hsn", "tax_amount"]))
    penalty = float(config.get("penalty_per_invoice", 0.0))
    missing = 0
    for invoice in facts.get("invoices", []):
        if any(invoice.get(field) in (None, "", 0, 0.0) for field in required):
            missing += 1
    if missing == 0:
        return False, None, 0.0
    deadline = _next_month_filing_day(today, int(config.get("filing_deadline_day", 11)))
    return True, deadline, missing * penalty


def _eway_bill_threshold(
    facts: dict[str, Any], config: dict[str, Any]
) -> tuple[bool, date | None, float]:
    threshold = float(config.get("threshold_value", 50000))
    exposure = 0.0
    deadlines: list[date] = []
    for consignment in facts.get("consignments", []):
        value = float(consignment.get("value", 0.0) or 0.0)
        if value > threshold and not bool(consignment.get("eway_bill_present", False)):
            exposure += value
            movement = consignment.get("movement_date")
            if movement is not None:
                deadlines.append(_parse_date(movement))
    if exposure <= 0:
        return False, None, 0.0
    return True, min(deadlines) if deadlines else None, exposure


def _fssai_licence_renewal(
    facts: dict[str, Any], config: dict[str, Any]
) -> tuple[bool, date | None, float]:
    today = _parse_date(facts.get("as_of"))
    warning_days = int(config.get("warning_days", 30))
    penalty = float(config.get("penalty_if_expired", 0.0))
    deadlines: list[date] = []
    exposure = 0.0
    for licence in facts.get("licences", []):
        expiry = _parse_date(licence.get("expiry_date"))
        days_left = (expiry - today).days
        if days_left <= warning_days:
            deadlines.append(expiry)
            if days_left < 0:
                exposure += penalty
    if not deadlines:
        return False, None, 0.0
    return True, min(deadlines), exposure


EVALUATORS: dict[str, Evaluator] = {
    "msmed_payment_delay": _msmed_payment_delay,
    "section_43bh_disallowance": _section_43bh_disallowance,
    "gst_invoice_fields": _gst_invoice_fields,
    "eway_bill_threshold": _eway_bill_threshold,
    "fssai_licence_renewal": _fssai_licence_renewal,
}


def evaluate_rules(
    facts: dict[str, Any],
    *,
    rules: dict[str, Any] | None = None,
    rules_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Evaluate every rule and return citations with exposure."""
    document = rules if rules is not None else load_rules(rules_path)
    results: list[dict[str, Any]] = []
    for rule in document.get("rules", []):
        evaluator_name = rule.get("evaluator")
        config = dict(rule.get("config", {}))
        evaluator = EVALUATORS.get(str(evaluator_name))
        if evaluator is None:
            raise KeyError(f"No evaluator registered for rule {rule.get('id')!r}")
        triggered, deadline, exposure = evaluator(facts, config)
        results.append(
            {
                "rule_id": rule.get("id"),
                "triggered": triggered,
                "deadline": deadline.isoformat() if deadline else None,
                "rupee_exposure": round(float(exposure), 2),
                "source": rule.get("source"),
            }
        )
    return results
