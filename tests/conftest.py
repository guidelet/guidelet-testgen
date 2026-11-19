"""Test-environment normalization shared by the full suite."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def test_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give app factories an isolated test key independent of the host environment."""
    monkeypatch.setenv("TESTGEN_API_KEY", "testgen-unit-test-key")


def pytest_configure() -> None:
    """Keep stdlib temporary files inside the writable test workspace."""
    temporary_root = Path(__file__).resolve().parents[1] / ".test-tmp" / "python-temp"
    temporary_root.mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = str(temporary_root)
