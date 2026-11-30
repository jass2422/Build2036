from __future__ import annotations

from dataclasses import dataclass, field

from app.privacy.detector import PiiSpan

PREFIXES = {
    "GSTIN": "GSTIN",
    "PAN": "PAN",
    "AADHAAR": "AADHAAR",
    "MOBILE": "MOBILE",
    "UPI": "UPI",
    "BANK_ACCOUNT": "BANK",
    "AMOUNT": "AMT",
    "PARTY_NAME": "SUPPLIER",
}

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _alpha_label(index: int) -> str:
    label = ""
    n = index
    while True:
        n, rem = divmod(n, 26)
        label = ALPHABET[rem] + label
        if n == 0:
            break
        n -= 1
    return label


@dataclass
class TokenizationResult:
    masked_text: str
    token_map: dict[str, str] = field(default_factory=dict)  # token -> original
    reverse_map: dict[str, str] = field(default_factory=dict)  # original_key -> token


class Tokenizer:
    def __init__(self) -> None:
        self._counters: dict[str, int] = {}
        self._value_to_token: dict[tuple[str, str], str] = {}
        self.token_map: dict[str, str] = {}

    def _next_token(self, entity_type: str) -> str:
        prefix = PREFIXES.get(entity_type, entity_type.upper())
        count = self._counters.get(prefix, 0) + 1
        self._counters[prefix] = count
        if prefix in {"SUPPLIER"}:
            return f"{prefix}_{_alpha_label(count - 1)}"
        return f"{prefix}_{count}"

    def token_for(self, entity_type: str, value: str) -> str:
        key = (entity_type, value.strip())
        if key not in self._value_to_token:
            token = self._next_token(entity_type)
            self._value_to_token[key] = token
            self.token_map[token] = value
        return self._value_to_token[key]


def tokenize_text(text: str, spans: list[PiiSpan]) -> TokenizationResult:
    tokenizer = Tokenizer()
    ordered = sorted(spans, key=lambda s: (s.start, s.end))
    parts: list[str] = []
    cursor = 0
    for span in ordered:
        if span.start < cursor:
            continue
        parts.append(text[cursor:span.start])
        parts.append(tokenizer.token_for(span.entity_type, span.value))
        cursor = span.end
    parts.append(text[cursor:])
    return TokenizationResult(masked_text="".join(parts), token_map=tokenizer.token_map)
