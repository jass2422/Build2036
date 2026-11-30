from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import vault_path as default_vault_path


def _key_path() -> Path:
    return default_vault_path().with_suffix(".key")


def _load_or_create_key() -> bytes:
    env_key = os.environ.get("VYAPAROS_VAULT_KEY")
    if env_key:
        return env_key.encode() if isinstance(env_key, str) else env_key
    key_file = _key_path()
    if key_file.exists():
        return key_file.read_bytes().strip()
    key = Fernet.generate_key()
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_bytes(key)
    try:
        os.chmod(key_file, 0o600)
    except Exception:
        pass
    return key


def _fernet() -> Fernet:
    return Fernet(_load_or_create_key())


def _read_all(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = path.read_bytes()
    if not raw:
        return {}
    try:
        decrypted = _fernet().decrypt(raw)
    except InvalidToken as exc:
        raise ValueError("Vault key does not match encrypted vault file") from exc
    return json.loads(decrypted.decode("utf-8"))


def _write_all(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    path.write_bytes(_fernet().encrypt(payload))


def store_token_map(call_id: str, token_map: dict[str, str], *, path: str | Path | None = None) -> None:
    vault = Path(path) if path else default_vault_path()
    data = _read_all(vault)
    data[call_id] = token_map
    _write_all(vault, data)


def load_token_map(call_id: str, *, path: str | Path | None = None) -> dict[str, str]:
    vault = Path(path) if path else default_vault_path()
    data = _read_all(vault)
    return dict(data.get(call_id, {}))
