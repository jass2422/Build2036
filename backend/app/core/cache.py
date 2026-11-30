from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any

from app.core.config import cache_path as default_cache_path


def _connect(path: str | Path | None = None) -> sqlite3.Connection:
    p = Path(path) if path else default_cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS llm_cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.commit()
    return conn


def prompt_hash(masked_prompt: str) -> str:
    return hashlib.sha256(masked_prompt.encode("utf-8")).hexdigest()


def get(masked_prompt: str, *, path: str | Path | None = None) -> str | None:
    key = prompt_hash(masked_prompt)
    with _connect(path) as conn:
        row = conn.execute("SELECT value FROM llm_cache WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else None


def set(masked_prompt: str, value: str, *, path: str | Path | None = None) -> None:
    key = prompt_hash(masked_prompt)
    with _connect(path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO llm_cache (key, value) VALUES (?, ?)",
            (key, value),
        )
        conn.commit()
