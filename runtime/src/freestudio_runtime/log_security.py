"""Redact credentials from log records and audit existing log files safely."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

SECRET_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"sk-[A-Za-z0-9_-]{8,}",
        r"Bearer\s+[A-Za-z0-9_.-]{8,}",
        r"(\b(?:api[_-]?key|access[_-]?token|password|secret|token|authorization)\b\s*[:=]\s*)([\"']?)([^\"'\s,;}]{4,})\2",
    )
)


def redact_text(text: str) -> str:
    """Return text with high-confidence credentials replaced, never logging the secret."""
    redacted = text
    redacted = SECRET_PATTERNS[0].sub("sk-[REDACTED]", redacted)
    redacted = SECRET_PATTERNS[1].sub("Bearer [REDACTED]", redacted)
    redacted = SECRET_PATTERNS[2].sub(
        lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]{match.group(2)}",
        redacted,
    )
    return redacted


def contains_secret(text: str) -> bool:
    return any(pattern.search(text) for pattern in SECRET_PATTERNS)


class SecretRedactingFilter(logging.Filter):
    """Redact both formatted messages and exception text before handlers write them."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = redact_text(message)
        record.args = ()
        if record.exc_text:
            record.exc_text = redact_text(record.exc_text)
        return True


def audit_log_files(logs_dir: Path) -> dict[str, Any]:
    """Audit logs without returning or printing any matched credential."""
    files_scanned = 0
    findings = 0
    locations: list[dict[str, Any]] = []
    if not logs_dir.exists():
        return {"filesScanned": 0, "findings": 0, "locations": locations}
    for path in sorted(logs_dir.iterdir()):
        if not path.is_file() or path.is_symlink():
            continue
        files_scanned += 1
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line_number, line in enumerate(handle, start=1):
                    if contains_secret(line):
                        findings += 1
                        locations.append({"file": path.name, "line": line_number})
        except OSError:
            # An unreadable log is an audit finding, but its contents are not
            # included in the result or logs.
            findings += 1
            locations.append({"file": path.name, "line": 0})
    return {"filesScanned": files_scanned, "findings": findings, "locations": locations}
