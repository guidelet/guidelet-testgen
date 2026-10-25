"""Validation and naming rules for statement versions."""

from __future__ import annotations

import re


MAX_STATEMENT_CHARS = 2_000_000


def normalize_statement(value: str) -> str:
    statement = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(statement) < 80:
        raise ValueError("statement must contain at least 80 characters")
    if len(statement) > MAX_STATEMENT_CHARS:
        raise ValueError("statement exceeds the 2000000 character limit")
    lowered = statement.casefold()
    if not any(marker in lowered for marker in ("input", "đầu vào", "dữ liệu vào")):
        raise ValueError("statement must contain an Input section")
    if not any(marker in lowered for marker in ("output", "đầu ra", "kết quả")):
        raise ValueError("statement must contain an Output section")
    return statement + "\n"


def statement_title(statement: str, fallback: str) -> str:
    heading = re.search(r"(?m)^#\s+(.+?)\s*$", statement)
    title = heading.group(1).strip() if heading else fallback
    return title[:160]
