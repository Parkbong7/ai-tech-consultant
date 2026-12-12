from datetime import datetime, timezone
import re
from typing import Any


def utc_now() -> datetime:
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc)


def sanitize_delimited_text(text: str, tag_name: str) -> str:
    """Neutralize closing/opening delimiter tags inside untrusted text."""
    pattern = re.compile(rf"</?\s*{re.escape(tag_name)}\s*>", flags=re.IGNORECASE)
    return pattern.sub("[redacted-tag]", text)


def clean_string_list(raw: Any, field_name: str) -> list[str]:
    """Validate and trim a JSON list of non-empty strings."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{field_name} must be a list of strings.")
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            raise ValueError(f"All items in {field_name} must be strings.")
        text = item.strip()
        if text:
            cleaned.append(text)
    return cleaned


def require_non_empty_str(raw: Any, field_name: str) -> str:
    """Validate and return a non-empty stripped string."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    return raw.strip()


def parse_hours(raw: Any, field_name: str) -> float:
    """Validate and round a non-negative numeric hour value."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"{field_name} must be a number.")
    value = float(raw)
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative.")
    return round(value, 2)


def merge_unique_strings(*lists: list[str]) -> list[str]:
    """Combine multiple string lists while preserving order and removing duplicates."""
    seen: set[str] = set()
    merged: list[str] = []
    for entries in lists:
        for item in entries:
            cleaned = item.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                merged.append(cleaned)
    return merged
