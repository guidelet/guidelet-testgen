"""Run endpoints must answer 503 when no conversation service is configured (V4)."""

from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testgen.controller.http import create_chat_router


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_chat_router(MagicMock(), authenticate=lambda: None, conversations=None))
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/v1/chats/c1/runs"),
        ("get", "/v1/chats/c1/runs/r1"),
        ("delete", "/v1/chats/c1/runs/r1"),
        ("get", "/v1/chats/c1/runs/r1/events"),
        ("get", "/v1/chats/c1/runs/r1/updates"),
    ],
)
def test_run_endpoints_report_missing_service(client: TestClient, method: str, path: str) -> None:
    response = client.request(method, path)
    assert response.status_code == 503
