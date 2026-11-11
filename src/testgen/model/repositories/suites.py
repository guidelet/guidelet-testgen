"""Persistence port for publishing immutable test suites."""

from __future__ import annotations

from typing import Protocol

from testgen.model.entities import Chat, TestSuite


class TestSuiteRepository(Protocol):
    def publish_suite(self, chat_id: str, suite: TestSuite) -> None: ...

    def get_suite(self, suite_id: str) -> TestSuite | None: ...

    def get_chat_suite(self, chat_id: str) -> TestSuite | None: ...

    def get(self, chat_id: str) -> Chat | None: ...
