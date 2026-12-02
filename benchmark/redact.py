"""Log redaction utilities."""

from __future__ import annotations

import re

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"(ua_token=)('[^']*'|\"[^\"]*\"|[^,)\s]+)"),
        r"\1'<redacted>'",
    ),
    (
        re.compile(r"(pro=)('[^']*'|\[[^\]]*\]|[^,)\s]+)"),
        r"\1'<redacted>'",
    ),
    (
        re.compile(r"(https?_proxy=)('[^']*'|\"[^\"]*\"|[^,)\s]+)", re.I),
        r"\1'<redacted>'",
    ),
    (
        re.compile(
            r"((?:token|password|passwd|secret)[=:]\s*)"
            r"('[^']*'|\"[^\"]*\"|\S+)",
            re.I,
        ),
        r"\1<redacted>",
    ),
    (re.compile(r"(\w+://)[^/\s:@]+:[^/\s@]+@"), r"\1<redacted>@"),
]

_NONE_TRAILING_PUNCTUATION = ",);"


def _is_none_value(match: re.Match[str]) -> bool:
    """Return whether the captured value is exactly None, ignoring punctuation."""
    if match.re.groups < 2:
        return False
    value = match.group(2)
    return value is not None and value.rstrip(_NONE_TRAILING_PUNCTUATION) == "None"


def _replace_secret(match: re.Match[str], replacement: str) -> str:
    """Apply a replacement unless its captured value is the literal None."""
    if _is_none_value(match):
        return match.group(0)
    if "<redacted>" in match.group(0):
        return match.group(0)
    return match.expand(replacement)


def redact(
    text: str,
    *,
    redact_paths: bool,
    home: str | None,
    hostname: str | None,
) -> str:
    """Redact secrets and, optionally, local paths and hostnames."""
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(
            lambda match, replacement=replacement: _replace_secret(match, replacement),
            text,
        )

    if not redact_paths:
        return text

    if home:
        text = text.replace(home, "~")
    elif home is None:
        text = re.sub(r"/home/[^/\s']+", "/home/<user>", text)
    if hostname:
        text = text.replace(hostname, "<host>")
    return text
