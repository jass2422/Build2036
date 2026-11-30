from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = ROOT / "backend"
DEFAULT_DB_PATH = BACKEND_DIR / "vyaparos.db"
DEFAULT_VAULT_PATH = BACKEND_DIR / "privacy_vault.enc"
DEFAULT_CACHE_PATH = BACKEND_DIR / "llm_cache.db"


def load_dotenv(path: str | Path | None = None) -> None:
    candidates = [Path(path)] if path else [BACKEND_DIR / ".env", ROOT / ".env"]
    for env_path in candidates:
        if not env_path.exists():
            continue
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv()


def get_env(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


def db_path() -> Path:
    return Path(get_env("VYAPAROS_DB", str(DEFAULT_DB_PATH)))


def vault_path() -> Path:
    return Path(get_env("VYAPAROS_VAULT_PATH", str(DEFAULT_VAULT_PATH)))


def cache_path() -> Path:
    return Path(get_env("VYAPAROS_CACHE_PATH", str(DEFAULT_CACHE_PATH)))


def upload_dir() -> Path:
    return Path(get_env("VYAPAROS_UPLOAD_DIR", str(BACKEND_DIR / "app" / "data" / "uploads")))
