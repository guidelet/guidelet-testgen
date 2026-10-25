"""Service boundary for external platforms using the shared judge."""

from abc import ABC, abstractmethod


class OnlineJudgePort(ABC):
    @abstractmethod
    def languages(self) -> list[dict]:
        """Return public runtime IDs and display names from the judge catalog."""

    @abstractmethod
    def judge(self, request: dict) -> dict:
        """Compile and judge one submission; infrastructure errors must raise."""
