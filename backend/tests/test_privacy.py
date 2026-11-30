from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.core.llm_router import LLMRouter
from app.privacy.detector import detect_pii
from app.privacy.egress_guard import EgressGuardError, assert_no_pii
from app.privacy.rehydrate import rehydrate
from app.privacy.tokenizer import tokenize_text


def test_round_trip_restores_values(tmp_path: Path) -> None:
    db = tmp_path / "demo.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE parties (party_id TEXT, name TEXT, category TEXT)")
    conn.execute("INSERT INTO parties VALUES ('P1','Indore Packaging Works','micro')")
    conn.commit()
    conn.close()

    text = (
        "Pay Indore Packaging Works â‚¹1,20,000 to GSTIN 23AAAAA0000A1Z5 "
        "PAN AAAAA0000A mobile 9876543210 UPI sunita@okhdfcbank aadhaar 1234 5678 9012."
    )
    spans = detect_pii(text, db_path=db)
    result = tokenize_text(text, spans)
    assert "Indore Packaging Works" not in result.masked_text
    assert "23AAAAA0000A1Z5" not in result.masked_text
    assert "9876543210" not in result.masked_text
    assert "sunita@okhdfcbank" not in result.masked_text
    restored = rehydrate(result.masked_text, result.token_map)
    assert restored == text


def test_egress_guard_blocks_leaked_gstin() -> None:
    with pytest.raises(EgressGuardError):
        assert_no_pii("Draft message to 23AAAAA0000A1Z5 about payment")


def test_provider_never_receives_pii(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("VYAPAROS_CACHE_PATH", str(tmp_path / "cache.db"))
    monkeypatch.setenv("VYAPAROS_VAULT_PATH", str(tmp_path / "vault.enc"))
    monkeypatch.setenv("VYAPAROS_VAULT_KEY", "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=")

    seen: dict[str, str] = {}

    def fake_send(self, provider, prompt):  # noqa: ANN001
        seen["prompt"] = prompt
        seen["provider"] = provider.name
        return "Masked reply for SUPPLIER_A GSTIN_1 AMT_1"

    monkeypatch.setattr(LLMRouter, "_send", fake_send)
    router = LLMRouter(db_path=db)
    reply = router.complete(
        "draft reminder",
        {"supplier": "Indore Packaging Works", "gstin": "23AAAAA0000A1Z5", "amount": "â‚¹1,20,000"},
        "planner",
    )

    prompt = seen["prompt"]
    assert "Indore Packaging Works" not in prompt
    assert "23AAAAA0000A1Z5" not in prompt
    assert "1,20,000" not in prompt
    assert "SUPPLIER_A" in prompt or "GSTIN_1" in prompt or "AMT_1" in prompt
    assert "Indore Packaging Works" in reply
    assert "23AAAAA0000A1Z5" in reply

    conn = sqlite3.connect(db)
    row = conn.execute("SELECT masked_prompt, masked_reply, provider FROM llm_calls").fetchone()
    conn.close()
    assert row is not None
    assert "23AAAAA0000A1Z5" not in row[0]
    assert "23AAAAA0000A1Z5" not in row[1]
