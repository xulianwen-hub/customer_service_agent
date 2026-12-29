import re
from typing import Any

_SENSITIVE_KEYS = {
    "address",
    "email",
    "mobile",
    "password",
    "phone",
    "secret",
    "token",
}
_EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_PHONE_PATTERN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")


def redact_text(value: str) -> str:
    value = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", value)
    return _PHONE_PATTERN.sub("[REDACTED_PHONE]", value)


def redact_mapping(value: dict[str, Any]) -> dict[str, Any]:
    redacted: dict[str, Any] = {}
    for key, item in value.items():
        normalized_key = key.lower()
        if any(sensitive in normalized_key for sensitive in _SENSITIVE_KEYS):
            redacted[key] = "[REDACTED]"
        elif isinstance(item, dict):
            redacted[key] = redact_mapping(item)
        elif isinstance(item, str):
            redacted[key] = redact_text(item)
        elif isinstance(item, list):
            redacted[key] = [
                redact_mapping(element)
                if isinstance(element, dict)
                else redact_text(element)
                if isinstance(element, str)
                else element
                for element in item
            ]
        else:
            redacted[key] = item
    return redacted
