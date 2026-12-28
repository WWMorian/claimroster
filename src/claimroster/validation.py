"""Validation shared by the CLI and the ledger."""

import re
from datetime import datetime, timedelta, timezone

_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_CLAIM = re.compile(r"[0-9a-f]{32}")
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


class LedgerError(Exception):
    """Expected failures and their public process exit codes."""

    CODES = {"invalid": 2, "not_found": 3, "conflict": 4, "stale": 5, "storage": 6}

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.exit_code = self.CODES[code]


def label(value: str, field: str) -> str:
    if field == "resource":
        value = value.strip(" ")
    if not _LABEL.fullmatch(value):
        raise LedgerError(
            "invalid",
            f"Invalid {field}. Use 1-64 ASCII letters, digits, dots, underscores or "
            "hyphens, beginning with a letter or digit.",
        )
    return value.lower() if field == "resource" else value


def claim_key(value: str) -> str:
    if not _CLAIM.fullmatch(value):
        raise LedgerError("invalid", "A claim ID must be 32 lowercase hex digits.")
    return value


def note(value: str, field: str, limit: int = 1000) -> str:
    if not 1 <= len(value) <= limit or not value.strip() or not value.isprintable():
        raise LedgerError(
            "invalid", f"Use 1-{limit} printable characters for {field} on one nonblank line."
        )
    return value.strip()


def positive(value: int | str, field: str, maximum: int) -> int:
    text = str(value)
    if re.fullmatch(r"[0-9]{1,10}", text) and 1 <= int(text) <= maximum:
        return int(text)
    raise LedgerError("invalid", f"{field} must be a whole number from 1 to {maximum}.")


def timestamp(ms: int) -> str:
    return (_EPOCH + timedelta(milliseconds=ms)).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def public(row) -> dict:
    """Serialize a selected row without using local time or floating-point math."""
    return {
        key: timestamp(value) if key.endswith("_at") and value is not None else value
        for key, value in dict(row).items()
    }
