from dataclasses import dataclass
from typing import ClassVar

from testgen.checker import Checker, register_checker, require_expected


@register_checker
@dataclass(frozen=True)
class TokenChecker(Checker):
    kind: ClassVar[str] = "TOKEN"

    def accepts(self, actual: str, expected: str | None) -> bool:
        expected = require_expected(expected, self.kind)
        return actual.split() == expected.split()


@register_checker
@dataclass(frozen=True)
class CaseInsensitiveTokenChecker(Checker):
    kind: ClassVar[str] = "CASE_INSENSITIVE_TOKEN"

    def accepts(self, actual: str, expected: str | None) -> bool:
        expected = require_expected(expected, self.kind)
        return [value.casefold() for value in actual.split()] == [value.casefold() for value in expected.split()]
