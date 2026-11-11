"""Test-environment normalization shared by the full suite."""

from __future__ import annotations

import tempfile
from pathlib import Path


def pytest_configure() -> None:
    """Keep stdlib temporary files inside the writable test workspace."""
    temporary_root = Path(__file__).resolve().parents[1] / ".test-tmp" / "python-temp"
    temporary_root.mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = str(temporary_root)
