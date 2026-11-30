from __future__ import annotations

import re

from app.privacy.detector import detect_pii

MASK_TOKEN_RE = re.compile(
    r"\b(?:SUPPLIER_[A-Z]+|GSTIN_\d+|PAN_\d+|AADHAAR_\d+|MOBILE_\d+|UPI_\d+|BANK_\d+|AMT_\d+|PARTY_[A-Z0-9_]+)\b"
)
SAFE_MASK_RE = re.compile(r"\b[A-Z]{2,}(?:_[A-Z]+)*_\d+(?:\.\d+)?\b")
SAFE_RULE_PATTERNS = [
    re.compile(r"\bMSMED_\d+_DAY_PAYMENT\b"),
    re.compile(r"\bIT_43BH_YEAR_END_DISALLOWANCE\b"),
    re.compile(r"\bGST_INVOICE_FIELD_CHECK\b"),
    re.compile(r"\bEWAY_BILL_THRESHOLD\b"),
    re.compile(r"\bFSSAI_LICENCE_RENEWAL\b"),
    re.compile(r"\b[A-Z]{2,}(?:_[A-Z0-9]{2,})+\b"),
]


class EgressGuardError(ValueError):
    pass


def _is_mask_token(value: str) -> bool:
    v = value.strip()
    return bool(MASK_TOKEN_RE.fullmatch(v) or SAFE_MASK_RE.fullmatch(v))


def _is_safe_false_positive(entity_type: str, value: str) -> bool:
    v = (value or "").strip()
    if entity_type in {"DATE_TIME", "URL"}:
        return True
    if entity_type in {"PARTY_NAME", "LOCATION", "ORGANIZATION"}:
        if any(p.search(v) for p in SAFE_RULE_PATTERNS):
            return True
        if any(x in v for x in ["Act", "Rules", "Regulations", "Section", "Food Businesses"]):
            return True
        # business IDs/names in synthetic MSME context are masked upstream when real PII; allow common invoice/party labels
        if re.fullmatch(r"INV[0-9A-Z_-]+", v):
            return True
        if re.search(r"\b(Store|Mart|Traders|Suppliers|Distributors|Retailer|Wholesale|General|Provision|Sweets|Namkeen|Departmental|Super)\b", v, re.I):
            return True
    if entity_type in {"US_DRIVER_LICENSE", "PHONE_NUMBER"} and re.fullmatch(r"\d{4,8}(\.\d+)?", v):
        return True
    if entity_type == "MOBILE" and not re.search(r"\+?\d[\d\s-]{8,}\d", v):
        return True
    return False


def assert_no_pii(text: str, *, db_path=None, party_names: list[str] | None = None) -> None:
    spans = []
    for s in detect_pii(text, db_path=db_path, party_names=party_names):
        if _is_mask_token(s.value) or _is_safe_false_positive(s.entity_type, s.value):
            continue
        spans.append(s)
    if spans:
        leaked = ", ".join(sorted({span.entity_type for span in spans}))
        raise EgressGuardError(f"PII detected in egress text: {leaked}")


def scan(text: str, *, db_path=None, party_names: list[str] | None = None) -> list[dict]:
    spans = detect_pii(text, db_path=db_path, party_names=party_names)
    return [{"entity_type": s.entity_type, "start": s.start, "end": s.end, "value": s.value} for s in spans]
