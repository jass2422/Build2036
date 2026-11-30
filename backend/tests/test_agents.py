from __future__ import annotations

from datetime import date
from pathlib import Path

from app.agents.orchestrator import resume, start_run
from app.db.seed import seed_demo_db


def test_planted_scenario_creates_expected_actions(tmp_path: Path) -> None:
    db = tmp_path / "demo.db"
    seed_demo_db(db, as_of=date(2026, 11, 29))
    result = start_run({"text": "daily check"}, db_path=db, as_of="2026-11-29")
    assert result["status"] == "awaiting_approval"
    assert len(result["actions"]) >= 3
    types = {a["action_type"] for a in result["actions"]}
    assert "pay_supplier" in types
    assert any(a.get("rule_cited") for a in result["actions"] if a["action_type"] == "pay_supplier")
    assert all(a["priority_score"] > 0 for a in result["actions"])


def test_resume_approved_edited_rejected(tmp_path: Path) -> None:
    db = tmp_path / "demo.db"
    seed_demo_db(db, as_of=date(2026, 11, 29))
    result = start_run({"text": "daily check"}, db_path=db, as_of="2026-11-29")
    actions = result["actions"]
    decisions = [
        {"action_id": actions[0]["id"], "decision": "approve"},
        {"action_id": actions[1]["id"], "decision": "edit", "edited_message": "Edited message"},
        {"action_id": actions[2]["id"], "decision": "reject", "reason": "not now"},
    ]
    resumed = resume(result["run_id"], decisions, db_path=db)
    assert resumed["status"] == "completed"
    assert len(resumed["outbox"]) == 2
    assert any(m["message"] == "Edited message" for m in resumed["outbox"])
    statuses = {a["id"]: a["status"] for a in resumed["actions"]}
    assert statuses[actions[0]["id"]] == "approved"
    assert statuses[actions[1]["id"]] == "edited"
    assert statuses[actions[2]["id"]] == "rejected"
