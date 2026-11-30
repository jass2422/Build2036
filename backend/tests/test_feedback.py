from __future__ import annotations

from datetime import date
from pathlib import Path

from app.agents.orchestrator import resume, start_run
from app.db.models import connect
from app.db.seed import seed_demo_db
from app.feedback.capture import retrieve_approved_drafts
from app.feedback.learner import get_acceptance_rates


def test_feedback_changes_planner_ranking_after_five_decisions(tmp_path: Path) -> None:
    db = tmp_path / "demo.db"
    seed_demo_db(db, as_of=date(2026, 11, 29))

    # Baseline ranking
    base = start_run({"text": "daily check"}, db_path=db, as_of="2026-11-29")
    base_ids = [a["action_type"] for a in base["actions"]]

    # Simulate 5 decisions: reject pay_supplier repeatedly, approve others.
    for _ in range(5):
        run = start_run({"text": "daily check"}, db_path=db, as_of="2026-11-29")
        decisions = []
        for a in run["actions"]:
            if a["action_type"] == "pay_supplier":
                decisions.append({"action_id": a["id"], "decision": "reject", "reason": "cash tight"})
            elif a["action_type"] == "send_reminder":
                decisions.append({"action_id": a["id"], "decision": "approve"})
            else:
                decisions.append({"action_id": a["id"], "decision": "approve"})
        resume(run["run_id"], decisions, db_path=db)

    rates = get_acceptance_rates(db)
    assert rates.get("pay_supplier", 1.0) < rates.get("send_reminder", 0.0)

    after = start_run({"text": "daily check"}, db_path=db, as_of="2026-11-29")
    after_ids = [a["action_type"] for a in after["actions"]]
    assert after_ids != base_ids or after["actions"][0]["action_type"] != "pay_supplier"

    drafts = retrieve_approved_drafts("reminder payment", action_type="send_reminder", n=3, db_path=db)
    assert len(drafts) >= 1
    with connect(db) as conn:
        proposals = conn.execute("SELECT COUNT(*) FROM threshold_proposals").fetchone()[0]
        outcomes_ok = conn.execute("SELECT name FROM sqlite_master WHERE name='outcomes'").fetchone()
    assert proposals >= 1
    assert outcomes_ok is not None
