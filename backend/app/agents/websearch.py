from __future__ import annotations

from typing import Any

from app.core.llm_router import complete


def maybe_websearch(query: str | None, *, weak_retrieval: bool = False) -> dict[str, Any] | None:
    if not weak_retrieval or not query:
        return None
    # Fallback only: masked query, cited, unverified, no action.
    answer = complete(
        "Answer out-of-scope question from web fallback; label unverified and cite source.",
        {"masked_query": query, "label": "from the web, not verified"},
        "websearch",
    )
    return {
        "query": query,
        "answer": answer,
        "cited": True,
        "unverified": True,
        "label": "from the web, not verified",
    }
