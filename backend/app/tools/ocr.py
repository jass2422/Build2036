from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pypdf import PdfReader


def extract_text(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    suffix = p.suffix.lower()
    sidecar = p.with_name(p.name + ".txt")
    if suffix == ".pdf":
        res = _extract_pdf(p)
        if res.get("text"):
            return res
        if sidecar.exists():
            return {"text": sidecar.read_text(encoding="utf-8", errors="ignore"), "method": "synthetic_sidecar"}
        return res
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
        res = _extract_image(p)
        if res.get("text"):
            return res
        if sidecar.exists():
            return {"text": sidecar.read_text(encoding="utf-8", errors="ignore"), "method": "synthetic_sidecar"}
        return res
    if suffix in {".txt"}:
        return {"text": p.read_text(encoding="utf-8", errors="ignore"), "method": "text"}
    raise ValueError(f"Unsupported file type: {suffix}")


def _extract_pdf(path: Path) -> dict[str, Any]:
    reader = PdfReader(str(path))
    chunks = []
    for page in reader.pages:
        chunks.append(page.extract_text() or "")
    text = "\n".join(chunks).strip()
    if text:
        return {"text": text, "method": "pdf_text"}
    return _extract_image(path)


def _extract_image(path: Path) -> dict[str, Any]:
    # Try RapidOCR then pytesseract; fall back to Gemini vision only for synthetic images.
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore

        engine = RapidOCR()
        result, _ = engine(str(path))
        text = "\n".join([line[1] for line in result or [] if len(line) > 1]).strip()
        if text:
            return {"text": text, "method": "rapidocr"}
    except Exception:
        pass
    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore

        text = pytesseract.image_to_string(Image.open(path)).strip()
        if text:
            return {"text": text, "method": "pytesseract"}
    except Exception:
        pass
    text = _gemini_vision_fallback(path)
    if text:
        return {"text": text, "method": "gemini_vision_fallback"}
    return {"text": "", "method": "none"}


def _gemini_vision_fallback(path: Path) -> str:
    # Only for synthetic demo files; returns empty if unavailable.
    import base64
    import os

    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return ""
    try:
        import httpx

        data = base64.b64encode(path.read_bytes()).decode()
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        prompt = "Extract invoice text as plain text. Synthetic demo image only."
        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}",
            json={"contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": data}}]}]},
            timeout=30,
        )
        resp.raise_for_status()
        body = resp.json()
        return body["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return ""
