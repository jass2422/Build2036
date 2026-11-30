from __future__ import annotations

from typing import Any


ACTION_ACCEPTANCE_DEFAULT = 0.5


def _score(rupee_impact: float, urgency: float, acceptance: float) -> float:
    return round(float(rupee_impact) * float(urgency) * float(acceptance), 2)


def rank_actions(actions: list[dict[str, Any]], acceptance_rates: dict[str, float] | None = None) -> list[dict[str, Any]]:
    rates = acceptance_rates or {}
    ranked = []
    for action in actions:
        action_type = action["action_type"]
        acceptance = float(rates.get(action_type, ACTION_ACCEPTANCE_DEFAULT))
        action = {**action, "acceptance_rate": acceptance}
        action["priority_score"] = _score(action["rupee_impact"], action["urgency"], acceptance)
        ranked.append(action)
    ranked.sort(key=lambda a: a["priority_score"], reverse=True)
    return ranked
