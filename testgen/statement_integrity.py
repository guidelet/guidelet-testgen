"""Detect statements damaged at import.

Two defects were found in imported Codeforces statements (2026-11-14):

* truncation: a literal ``<`` (e.g. ``1 ≤ a < b ≤ 10^9``) was read as the start
  of an HTML tag, deleting text up to the next ``>`` - typically the rest of the
  Input section and the ``## Output`` heading;
* lost exponents: ``10<sup>9</sup>`` became ``109`` (already so in the
  open-r1/codeforces source), e.g. ``1 ≤ x ≤ 109``.

Truncation removes constraints, so generated validators accept out-of-range
inputs and correct submissions fail; such statements must be repaired before
use. Lost exponents are reported as a warning.
"""

from __future__ import annotations

import re

_SECTION = re.compile(r"^## (Input|Output)\s*$", re.MULTILINE)
_LOST_EXPONENT = re.compile(r"(?:≤ ?|·)10(?:[5-9]|1[0-8])\b")


def statement_issues(text: str) -> dict[str, list[str]]:
    """Return ``{"errors": [...], "warnings": [...]}`` for one statement.md."""
    errors, warnings = [], []
    sections = set(_SECTION.findall(text))
    for name in ("Input", "Output"):
        if name not in sections:
            errors.append(f"missing_{name.lower()}_section")
    if "Input" in sections and "Output" not in sections:
        body = text.split("## Input", 1)[1].split("## Examples", 1)[0]
        if re.search(r"\b(print|output)\b", body, re.IGNORECASE):
            errors.append("output_text_merged_into_input (likely '<' truncation)")
    lost = _LOST_EXPONENT.findall(text)
    if lost:
        warnings.append(f"lost_exponent x{len(lost)}: {', '.join(sorted(set(lost)))}")
    return {"errors": errors, "warnings": warnings}
