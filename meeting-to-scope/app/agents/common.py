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
