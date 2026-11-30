from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.core import cache
from app.core.config import db_path as default_db_path
from app.privacy.detector import detect_pii
from app.privacy.egress_guard import assert_no_pii
from app.privacy.rehydrate import rehydrate
from app.privacy.tokenizer import tokenize_text
from app.privacy.vault import store_token_map


@dataclass
class Provider:
    name: str
    base_url: str
    model: str
    env_key: str | None


PROVIDERS = [
    Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.0-flash", "GEMINI_API_KEY"),
    Provider("groq", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b", "GROQ_API_KEY"),
    Provider("openrouter", "https://openrouter.ai/api/v1", "openrouter/free", "OPENROUTER_API_KEY"),
    Provider("ollama", os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"), os.environ.get("OLLAMA_MODEL", "llama3.2:1b"), None),
]


def _ensure_llm_calls(db_path: str | Path) -> None:
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_calls (
                id TEXT PRIMARY KEY,
                created_at TEXT,
                agent TEXT,
                task TEXT,
                provider TEXT,
                model TEXT,
                masked_prompt TEXT,
                masked_reply TEXT,
                status TEXT,
                latency_ms REAL,
                task_type TEXT,
                agent_name TEXT,
                cache_hit INTEGER
            )
            """
        )
        cols = {r[1] for r in conn.execute("PRAGMA table_info(llm_calls)").fetchall()}
        for col, ddl in [("agent","TEXT"),("task","TEXT"),("status","TEXT"),("latency_ms","REAL"),("task_type","TEXT"),("agent_name","TEXT"),("cache_hit","INTEGER"),("masked_prompt","TEXT"),("masked_reply","TEXT"),("provider","TEXT"),("model","TEXT"),("created_at","TEXT")]:
            if col not in cols:
                conn.execute(f"ALTER TABLE llm_calls ADD COLUMN {col} {ddl}")
        conn.commit()


def _log_call(*, db_path: str | Path, call_id: str, agent: str, task: str, provider: str, model: str,
              masked_prompt: str, masked_reply: str, status: str, latency_ms: float) -> None:
    _ensure_llm_calls(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(llm_calls)").fetchall()}
        data = {
            "id": call_id, "created_at": str(time.time()), "agent": agent, "task": task,
            "provider": provider, "model": model, "masked_prompt": masked_prompt, "masked_reply": masked_reply,
            "status": status, "latency_ms": latency_ms, "task_type": task, "agent_name": agent,
            "cache_hit": 1 if status == "cache_hit" else 0,
        }
        data = {k: v for k, v in data.items() if k in cols}
        keys = ", ".join(data.keys())
        qs = ", ".join(["?"] * len(data))
        conn.execute(f"INSERT OR REPLACE INTO llm_calls ({keys}) VALUES ({qs})", tuple(data.values()))
        conn.commit()


def _stable_stub(masked_prompt: str, task: str, agent: str) -> str:
    digest = hashlib.sha256(f"{agent}|{task}|{masked_prompt}".encode("utf-8")).hexdigest()[:12]
    return f"[stub:{agent}:{task}] deterministic reply {digest} based on masked context."


class LLMRouter:
    def __init__(self, *, db_path: str | Path | None = None, timeout: float = 20.0) -> None:
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.timeout = timeout

    def _available_providers(self) -> list[Provider]:
        available = []
        for provider in PROVIDERS:
            if provider.env_key is None:
                if os.environ.get("OLLAMA_ENABLED") == "1":
                    available.append(provider)
                continue
            if os.environ.get(provider.env_key):
                available.append(provider)
        return available

    def _send(self, provider: Provider, prompt: str) -> str:
        headers = {"Content-Type": "application/json"}
        key = os.environ.get(provider.env_key) if provider.env_key else None
        if key:
            headers["Authorization"] = f"Bearer {key}"
        payload = {
            "model": provider.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        }
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(f"{provider.base_url.rstrip('/')}/chat/completions", headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
        return data["choices"][0]["message"]["content"]

    def _call_with_retry(self, provider: Provider, prompt: str) -> str:
        last_error: Exception | None = None
        for _ in range(2):
            try:
                return self._send(provider, prompt)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        assert last_error is not None
        raise last_error

    def complete(self, task: str, context: Any, agent: str) -> str:
        call_id = str(uuid.uuid4())
        raw_prompt = f"agent={agent}\ntask={task}\ncontext={json.dumps(context, ensure_ascii=False, default=str)}"
        extra_names: list[str] = []
        if isinstance(context, dict):
            for k, v in context.items():
                if any(s in k.lower() for s in ("supplier", "customer", "party", "name")) and isinstance(v, str):
                    extra_names.append(v)
        spans = detect_pii(raw_prompt, db_path=self.db_path, party_names=extra_names)
        masked = tokenize_text(raw_prompt, spans)
        masked_prompt = masked.masked_text
        assert_no_pii(masked_prompt, db_path=self.db_path)

        cached = cache.get(masked_prompt)
        if cached is not None:
            store_token_map(call_id, masked.token_map)
            _log_call(db_path=self.db_path, call_id=call_id, agent=agent, task=task, provider="cache", model="cache",
                      masked_prompt=masked_prompt, masked_reply=cached, status="cache_hit", latency_ms=0.0)
            return rehydrate(cached, masked.token_map)

        providers = self._available_providers()
        if not providers:
            reply = _stable_stub(masked_prompt, task, agent)
            store_token_map(call_id, masked.token_map)
            _log_call(db_path=self.db_path, call_id=call_id, agent=agent, task=task, provider="stub", model="stub",
                      masked_prompt=masked_prompt, masked_reply=reply, status="stub", latency_ms=0.0)
            return rehydrate(reply, masked.token_map)

        start = time.time()
        last_error: Exception | None = None
        for provider in providers:
            try:
                masked_reply = self._call_with_retry(provider, masked_prompt)
                latency = (time.time() - start) * 1000
                cache.set(masked_prompt, masked_reply)
                store_token_map(call_id, masked.token_map)
                _log_call(db_path=self.db_path, call_id=call_id, agent=agent, task=task, provider=provider.name,
                          model=provider.model, masked_prompt=masked_prompt, masked_reply=masked_reply,
                          status="ok", latency_ms=latency)
                return rehydrate(masked_reply, masked.token_map)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue

        reply = _stable_stub(masked_prompt, task, agent)
        latency = (time.time() - start) * 1000
        store_token_map(call_id, masked.token_map)
        _log_call(db_path=self.db_path, call_id=call_id, agent=agent, task=task, provider="stub", model="stub",
                  masked_prompt=masked_prompt, masked_reply=reply, status=f"fallback:{type(last_error).__name__}", latency_ms=latency)
        return rehydrate(reply, masked.token_map)


_default_router: LLMRouter | None = None


def get_router() -> LLMRouter:
    global _default_router
    if _default_router is None:
        _default_router = LLMRouter()
    return _default_router


def complete(task: str, context: Any, agent: str) -> str:
    return get_router().complete(task, context, agent)
