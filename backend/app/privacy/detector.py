from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import db_path as default_db_path

GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
AADHAAR_RE = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b")
MOBILE_RE = re.compile(r"(?<!\d)(?:\+91[- ]?|0)?[6-9]\d{9}(?!\d)")
UPI_RE = re.compile(r"\b[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}\b")
BANK_RE = re.compile(r"\b\d{9,18}\b")
AMOUNT_RE = re.compile(r"(?:₹|â‚¹|Rs\.?|INR)\s?[0-9][0-9,]*(?:\.\d{1,2})?", re.IGNORECASE)

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("GSTIN", GSTIN_RE),
    ("PAN", PAN_RE),
    ("AADHAAR", AADHAAR_RE),
    ("MOBILE", MOBILE_RE),
    ("UPI", UPI_RE),
    ("AMOUNT", AMOUNT_RE),
    ("BANK_ACCOUNT", BANK_RE),
]


@dataclass
class PiiSpan:
    entity_type: str
    start: int
    end: int
    value: str
    score: float = 1.0


def _load_party_names(db: str | Path | None = None) -> list[str]:
    path = Path(db) if db else default_db_path()
    if not path.exists():
        return []
    try:
        conn = sqlite3.connect(str(path))
        rows = conn.execute("SELECT name FROM parties WHERE name IS NOT NULL AND trim(name) != ''").fetchall()
        conn.close()
    except Exception:
        return []
    names = []
    for (name,) in rows:
        text = str(name).strip()
        if len(text) >= 2:
            names.append(text)
    return names


def _regex_spans(text: str, party_names: list[str] | None = None) -> list[PiiSpan]:
    spans: list[PiiSpan] = []
    for entity, pattern in PATTERNS:
        for match in pattern.finditer(text):
            value = match.group(0)
            if entity == "BANK_ACCOUNT":
                if any(s.entity_type == "MOBILE" and s.start <= match.start() and s.end >= match.end() for s in spans):
                    continue
            spans.append(PiiSpan(entity, match.start(), match.end(), value))
    for name in party_names or []:
        if not name.strip():
            continue
        escaped = re.escape(name.strip())
        for match in re.finditer(rf"(?i)\b{escaped}\b", text):
            spans.append(PiiSpan("PARTY_NAME", match.start(), match.end(), match.group(0)))
    return _dedupe(spans)


def _presidio_spans(text: str, party_names: list[str] | None = None) -> list[PiiSpan]:
    try:
        from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
        from presidio_analyzer.nlp_engine import NlpEngineProvider
    except Exception:
        return []
    try:
        provider = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_lg"}],
        })
        nlp_engine = provider.create_engine()
        registry = RecognizerRegistry()
        registry.load_predefined_recognizers(nlp_engine=nlp_engine)
        analyzer = AnalyzerEngine(nlp_engine=nlp_engine, registry=registry, supported_languages=["en"])
    except Exception:
        try:
            analyzer = AnalyzerEngine()
        except Exception:
            return []

    try:
        custom = [
            PatternRecognizer(supported_entity="IN_GSTIN", name="GSTIN_CUSTOM", patterns=[Pattern("gstin", GSTIN_RE.pattern, 0.95)]),
            PatternRecognizer(supported_entity="IN_PAN", name="PAN_CUSTOM", patterns=[Pattern("pan", PAN_RE.pattern, 0.95)]),
            PatternRecognizer(supported_entity="IN_AADHAAR", name="AADHAAR_CUSTOM", patterns=[Pattern("aadhaar", AADHAAR_RE.pattern, 0.9)]),
            PatternRecognizer(supported_entity="UPI_ID", name="UPI_CUSTOM", patterns=[Pattern("upi", UPI_RE.pattern, 0.8)]),
            PatternRecognizer(supported_entity="INR_AMOUNT", name="AMOUNT_CUSTOM", patterns=[Pattern("amount", AMOUNT_RE.pattern, 0.8)]),
        ]
        if party_names:
            custom.append(PatternRecognizer(supported_entity="PARTY_NAME", name="PARTY_NAME_CUSTOM", deny_list=party_names))
        for recognizer in custom:
            try:
                analyzer.registry.add_recognizer(recognizer)
            except Exception:
                pass
        results = analyzer.analyze(text=text, language="en")
    except Exception:
        return []
    mapped: list[PiiSpan] = []
    mapping = {
        "IN_GSTIN": "GSTIN", "IN_PAN": "PAN", "IN_AADHAAR": "AADHAAR", "PHONE_NUMBER": "MOBILE",
        "UPI_ID": "UPI", "INR_AMOUNT": "AMOUNT", "PARTY_NAME": "PARTY_NAME", "PERSON": "PARTY_NAME",
        "ORGANIZATION": "PARTY_NAME", "ORG": "PARTY_NAME", "WORK_OF_ART": "PARTY_NAME",
        "IBAN_CODE": "BANK_ACCOUNT", "US_BANK_NUMBER": "BANK_ACCOUNT",
    }
    for r in results:
        entity = mapping.get(r.entity_type, r.entity_type)
        mapped.append(PiiSpan(entity, r.start, r.end, text[r.start:r.end], float(r.score)))
    return mapped


def _dedupe(spans: list[PiiSpan]) -> list[PiiSpan]:
    if not spans:
        return []
    spans = sorted(spans, key=lambda s: (s.start, -(s.end - s.start), -s.score))
    kept: list[PiiSpan] = []
    for span in spans:
        if any(k.start <= span.start and k.end >= span.end for k in kept):
            continue
        kept = [k for k in kept if not (span.start <= k.start and span.end >= k.end)]
        kept.append(span)
    return sorted(kept, key=lambda s: s.start)


def detect_pii(text: str, *, db_path: str | Path | None = None, party_names: list[str] | None = None) -> list[PiiSpan]:
    names = list(party_names or [])
    names.extend(_load_party_names(db_path))
    names = list(dict.fromkeys(n.strip() for n in names if n and n.strip()))
    spans = _regex_spans(text, names)
    spans.extend(_presidio_spans(text, names))
    # Avoid masking mobile as bank account
    mobile_spans = [s for s in spans if s.entity_type == "MOBILE"]
    filtered = []
    for s in spans:
        if s.entity_type == "BANK_ACCOUNT" and any(m.start <= s.start and m.end >= s.end for m in mobile_spans):
            continue
        if s.entity_type == "AADHAAR" and not re.fullmatch(r"\d{4}[ -]?\d{4}[ -]?\d{4}", s.value):
            continue
        filtered.append(s)
    return _dedupe(filtered)
