from __future__ import annotations


def rehydrate(text: str, token_map: dict[str, str]) -> str:
    result = text
    for token, original in sorted(token_map.items(), key=lambda item: len(item[0]), reverse=True):
        result = result.replace(token, original)
    return result
