from __future__ import annotations

"""Recent run IDs (for Live Run Trace):
- 306d74b9-f8fc-47fe-af46-a95697b8be44 (completed)
- e7ff8466-dd58-4459-bb5b-95efca4964b1 (completed)
- d1c4b2cf-686e-4ebc-97dc-dc5eb175a36b (completed)"""
"""5b322e8a-e33b-4222-bf61-f32264309762 | compliance | cache_hit
aa746bc4-a600-4b0f-a588-906a49b4f61b | inventory | cache_hit
409fe1b4-d381-4e78-a123-97f589a2719a | cashflow | cache_hit
58dc4c24-6bff-4d0a-b010-a92667d2aa8a | intake | cache_hit
5a8db825-007c-4146-9341-b8821355c1ec | compliance | openrouter/ok"""

from datetime import date
from pathlib import Path

import pytest

from app.tools.anomaly import flag_purchase_anomalies
from app.tools.forecast import forecast_cash_30d
from app.tools.rules_engine import evaluate_rules, load_rules
from app.tools.sql_facts import (
    cash_position,
    payables_due,
    receivables_ageing,
    stock_cover_days,
)

AS_OF = date(2026, 11, 29)


def test_receivables_ageing_buckets(demo_db: Path) -> None:
    report = receivables_ageing(as_of=AS_OF, db_path=demo_db)
    assert report["total"] == pytest.approx(115000)
    assert report["buckets"] == {
        "0-30": pytest.approx(50000),
        "31-60": pytest.approx(30000),
        "61-90": pytest.approx(20000),
        "90+": pytest.approx(15000),
    }
    assert len(report["invoices"]) == 4


def test_payables_due_respects_legal_limit(demo_db: Path) -> None:
    within_ten = payables_due(10, as_of=AS_OF, db_path=demo_db)
    assert [row["invoice_id"] for row in within_ten] == ["PAY-1"]
    assert within_ten[0]["overdue"] is True
    assert within_ten[0]["days_to_legal_limit"] == -15
    assert within_ten[0]["legal_deadline"] == "2026-11-14"

    within_thirty = payables_due(30, as_of=AS_OF, db_path=demo_db)
    ids = [row["invoice_id"] for row in within_thirty]
    assert ids == ["PAY-1", "PAY-2"]
    assert payables_due(-100, as_of=AS_OF, db_path=demo_db) == []


def test_stock_cover_days(demo_db: Path) -> None:
    assert stock_cover_days("Namkeen Mix", db_path=demo_db) == pytest.approx(15.0)
    assert stock_cover_days("I1", db_path=demo_db) == pytest.approx(15.0)
    assert stock_cover_days("Edible Oil", db_path=demo_db) is None
    with pytest.raises(KeyError):
        stock_cover_days("Missing item", db_path=demo_db)


def test_cash_position(demo_db: Path) -> None:
    position = cash_position(as_of=AS_OF, db_path=demo_db)
    assert position["cash_balance"] == pytest.approx(265000)
    assert position["receivables_outstanding"] == pytest.approx(115000)
    assert position["payables_outstanding"] == pytest.approx(270000)
    assert position["net_position"] == pytest.approx(110000)


def test_cash_forecast_shape_and_error(demo_db: Path) -> None:
    result = forecast_cash_30d(db_path=demo_db)
    assert result["horizon"] == 30
    assert len(result["forecast"]) == 30
    assert all(isinstance(value, float) for value in result["forecast"])
    assert result["rmse"] >= 0
    assert result["mape"] >= 0
    assert result["method"] in {"simple_exp_smoothing", "fallback_mean"}


def test_purchase_anomalies_flag_planted_outliers(demo_db: Path) -> None:
    flags = flag_purchase_anomalies(db_path=demo_db)
    flagged = {row["purchase_id"] for row in flags if row["is_anomaly"]}
    assert "PUR-PRICE" in flagged
    assert "PUR-QTY" in flagged
    price_row = next(row for row in flags if row["purchase_id"] == "PUR-PRICE")
    assert price_row["reason"]
    assert 0 < sum(1 for row in flags if row["is_anomaly"]) < len(flags)


def test_rules_engine_planted_scenario(demo_facts: dict) -> None:
    results = {row["rule_id"]: row for row in evaluate_rules(demo_facts)}

    msmed = results["MSMED_45_DAY_PAYMENT"]
    assert msmed["triggered"] is True
    assert msmed["rupee_exposure"] == pytest.approx(120000)
    assert msmed["deadline"] == "2026-11-14"
    assert "MSMED" in msmed["source"]

    section_43bh = results["IT_43BH_YEAR_END_DISALLOWANCE"]
    assert section_43bh["triggered"] is True
    assert section_43bh["rupee_exposure"] == pytest.approx(180000)
    assert section_43bh["deadline"] == "2027-03-31"

    gst = results["GST_INVOICE_FIELD_CHECK"]
    assert gst["triggered"] is True
    assert gst["rupee_exposure"] == pytest.approx(1000)
    assert gst["deadline"] == "2026-12-11"

    eway = results["EWAY_BILL_THRESHOLD"]
    assert eway["triggered"] is True
    assert eway["rupee_exposure"] == pytest.approx(85000)
    assert eway["deadline"] == "2026-11-30"

    fssai = results["FSSAI_LICENCE_RENEWAL"]
    assert fssai["triggered"] is True
    assert fssai["rupee_exposure"] == pytest.approx(0)
    assert fssai["deadline"] == "2026-12-11"


def test_rules_engine_clean_facts_do_not_trigger() -> None:
    results = evaluate_rules(
        {"as_of": AS_OF, "payables": [], "invoices": [], "consignments": [], "licences": []}
    )
    assert all(result["triggered"] is False for result in results)
    assert all(result["rupee_exposure"] == 0 for result in results)


def test_all_thresholds_marked_verify_with_ca() -> None:
    document = load_rules()
    assert len(document["rules"]) == 5
    for rule in document["rules"]:
        assert rule["config"]["verify"] == "verify with CA"
        assert rule["source"]
