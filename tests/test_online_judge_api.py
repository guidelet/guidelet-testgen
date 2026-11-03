"""Contracts for the independent judging API and ONLINE_JUDGE compilation."""

from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from testgen.controller.http.online_judge import create_online_judge_router
from testgen.docker_judge import DockerJudge
from testgen.domain import Solution
from testgen.infrastructure.online_judge import DockerOnlineJudge
from testgen.model.online_judge import OnlineJudgePort


class FakeJudge(OnlineJudgePort):
    def languages(self):
        return [{"id": "cpp20", "name": "C++20", "mode": "ONLINE_JUDGE"}]

    def judge(self, request):
        assert request["mode"] == "ONLINE_JUDGE"
        return {"mode": "ONLINE_JUDGE", "results": [{"id": "t1", "verdict": "AC"}]}


def client():
    app = FastAPI()
    app.include_router(create_online_judge_router(FakeJudge(), lambda: None))
    return TestClient(app)


def payload():
    return {"mode": "ONLINE_JUDGE", "language": "cpp20", "source": "int main(){}",
            "tests": [{"id": "t1", "input_text": "", "expected_output": ""}]}


def test_judge_contract():
    with client() as api:
        assert api.get("/v1/judge/languages").json()[0]["id"] == "cpp20"
        assert api.post("/v1/judge/evaluate", json=payload()).json()["results"][0]["verdict"] == "AC"
        body = payload()
        body["mode"] = "native"
        assert api.post("/v1/judge/evaluate", json=body).status_code == 422
        body = payload()
        body["language"] = "unsupported"
        assert api.post("/v1/judge/evaluate", json=body).status_code == 422
        body = payload()
        body["tests"] *= 2
        assert api.post("/v1/judge/evaluate", json=body).status_code == 422


def test_authentication_applies_to_both_endpoints():
    def deny():
        raise HTTPException(401, "invalid key")
    app = FastAPI()
    app.include_router(create_online_judge_router(FakeJudge(), deny))
    with TestClient(app) as api:
        assert api.get("/v1/judge/languages").status_code == 401
        assert api.post("/v1/judge/evaluate", json=payload()).status_code == 401


def test_runtime_catalog_and_online_judge_macro(tmp_path):
    service = DockerOnlineJudge(tmp_path / "jobs")
    assert {"c", "cpp20", "java", "python3"} <= {r["id"] for r in service.languages()}
    assert "python2" not in {r["id"] for r in service.languages()}
    source = tmp_path / "main.cpp"
    source.write_text("#ifndef ONLINE_JUDGE\n#error missing macro\n#endif\nint main(){}")
    judge = DockerJudge(tmp_path / "build")
    with patch.object(judge, "_run", return_value=(0, "", "", False, False, None)) as run:
        assert judge.compile(Solution("test", "user", "C++", source, dialect="C++20")).verdict == "PASS"
    assert "-DONLINE_JUDGE" in run.call_args.args[3]
