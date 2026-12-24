"""Compare JobHunter build identifiers such as 0.1.0 and v0.1.0.12."""
from __future__ import annotations


def normalize_version(value: str | None) -> str:
    raw = (value or "").strip()
    if raw.lower().startswith("v") and len(raw) > 1 and raw[1].isdigit():
        return raw[1:]
    return raw


def version_tuple(value: str | None) -> tuple[int, ...]:
    text = normalize_version(value)
    parts: list[int] = []
    for chunk in text.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts or (0,))


def is_newer(latest: str | None, current: str | None) -> bool:
    if not latest:
        return False
    cur = (current or "").strip().lower()
    if cur in {"", "local", "dev", "latest"}:
        return True
    return version_tuple(latest) > version_tuple(current)
