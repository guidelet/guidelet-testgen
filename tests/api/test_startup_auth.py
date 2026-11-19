"""Regression tests for fail-closed startup and HTTP authentication."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from testgen.api.app import create_app
from testgen.settings import ConfigError

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("key", "flags"), [(None, []), ("", []), ("   ", []), (None, ["--reload"])])
def test_serve_api_exits_when_key_is_missing_or_blank(key: str | None, flags: list[str]) -> None:
    env = os.environ.copy()
    if key is None:
        env.pop("TESTGEN_API_KEY", None)
    else:
        env["TESTGEN_API_KEY"] = key
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "serve_api.py"), "--host", "127.0.0.1", "--port", "0", *flags],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode != 0
    assert "TESTGEN_API_KEY must be set to a non-empty value" in result.stderr
    assert "Application startup complete" not in result.stderr


def test_app_factory_rejects_missing_key_before_creating_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESTGEN_API_KEY")
    jobs_root = tmp_path / "state" / "jobs"
    with pytest.raises(ConfigError, match="TESTGEN_API_KEY"):
        create_app(jobs_root=jobs_root)
    assert not jobs_root.parent.exists()


def test_judge_requires_configured_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTGEN_API_KEY", "judge-test-key")
    app = create_app(jobs_root=tmp_path / "jobs")
    monkeypatch.delenv("TESTGEN_API_KEY")
    with TestClient(app) as client:
        for headers in ({}, {"X-API-Key": "wrong-key"}):
            response = client.get("/v1/judge/languages", headers=headers)
            assert response.status_code == 401
            assert response.json() == {"detail": "invalid or missing API key"}
        assert client.get("/v1/judge/languages", headers={"X-API-Key": "judge-test-key"}).status_code == 200
