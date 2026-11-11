from dataclasses import dataclass
from typing import ClassVar

from testgen.checker import Checker, register_checker, require_expected


@register_checker
@dataclass(frozen=True)
class ExactChecker(Checker):
    kind: ClassVar[str] = "EXACT"

    def accepts(self, actual: str, expected: str | None) -> bool:
        expected = require_expected(expected, self.kind)
        return actual.replace("\r\n", "\n").rstrip("\n") == expected.replace("\r\n", "\n").rstrip("\n")
