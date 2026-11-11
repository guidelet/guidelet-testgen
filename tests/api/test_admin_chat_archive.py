"""Admin inventory stays separate from each user's private chat API."""

import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from testgen.api.app import create_app
from testgen.model.use_cases.chats import request_owner

STATEMENT = "# Sum\n\nRead two integers and print their sum.\n\nInput: two integers a and b.\n\nOutput: a + b.\n"


@pytest.mark.skipif(
    sys.platform == "win32",
    reason=(
        "hangs on Windows sandbox: TestClient.__enter__ blocks while AnyIO creates "
        "the asyncio socketpair in socket.accept"
    ),
)
def test_admin_sees_other_users_statement_tests_and_messages(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTGEN_API_KEY", "test-secret")
    root = Path(__file__).resolve().parents[2]
    db_path = tmp_path / "product.db"
    app = create_app(project_root=root, jobs_root=tmp_path / "jobs", chat_db_path=db_path)
    token = request_owner.set("usr_alice")
    try:
        chat = app.state.chats.create(problem_id="sum", statement=STATEMENT)
    finally:
        request_owner.reset(token)
    now = datetime.now(UTC).isoformat()
    artifact = tmp_path / "suite"
    artifact.mkdir()
    (artifact / "report.json").write_text(
        json.dumps(
            {
                "cases": [
                    {"input": "1 2\n", "expected": "3\n", "family": "sample"},
                ]
            }
        ),
        encoding="utf-8",
    )
    with sqlite3.connect(db_path) as db:
        db.execute(
            "INSERT INTO chat_messages VALUES (?, ?, ?, ?, ?)", ("msg_1", chat.id, "user", "Help me solve this", now)
        )
        db.execute(
            """INSERT INTO generation_jobs
            (id, chat_id, problem_version_id, status, stage, completed_units,
             total_units, percent, created_at) VALUES (?, ?, ?, ?, ?, 1, 1, 100, ?)""",
            ("job_1", chat.id, chat.problem_version.id, "succeeded", "done", now),
        )
        db.execute(
            """INSERT INTO test_suites VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("suite_1", chat.problem_version.id, "job_1", "ready", 1, "ready", "hash", str(artifact), now),
        )
        db.execute("UPDATE chats SET active_suite_id = ? WHERE id = ?", ("suite_1", chat.id))

    with TestClient(app) as client:
        alice = {"X-API-Key": "test-secret", "X-Product-User-ID": "usr_alice"}
        bob = {"X-API-Key": "test-secret", "X-Product-User-ID": "usr_bob"}
        admin = {"X-API-Key": "test-secret", "X-Product-User-ID": "usr_admin", "X-Product-Role": "ADMIN"}
        assert client.get("/v1/chats", headers=bob).json() == []
        assert client.get(f"/v1/chats/{chat.id}", headers=bob).status_code == 404
        assert client.get("/v1/admin-chats", headers=bob).status_code == 403
        assert client.get("/v1/admin-chats", headers={"X-Product-Role": "ADMIN"}).status_code == 401
        listing = client.get("/v1/admin-chats", headers=admin).json()
        assert listing[0]["id"] == chat.id
        assert listing[0]["owner_id"] == "usr_alice"
        detail = client.get(f"/v1/admin-chats/{chat.id}", headers=admin).json()
        assert detail["problem_version"]["statement"] == STATEMENT
        assert detail["testcases"] == [{"ordinal": 1, "input": "1 2\n", "expected": "3\n", "family": "sample"}]
        assert detail["messages"][0]["content"] == "Help me solve this"
        assert client.get(f"/v1/chats/{chat.id}", headers=alice).status_code == 200
