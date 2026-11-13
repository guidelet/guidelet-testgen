"""Run the existing Docker judge on a Windows host reached over SSH."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import threading
from pathlib import Path

from testgen.domain import Result, Solution
from testgen.infrastructure.judges.docker_judge import DockerJudge
from testgen.project_paths import SCRIPTS_DIR
from testgen.runtime import RuntimeCatalog

WORKER = SCRIPTS_DIR / "remote_judge_worker.py"


def _remote_worker_name() -> str:
    # Content-addressed, so a staged copy is never rewritten while another
    # judge process is executing it (Windows refuses to overwrite a file that
    # is open: two parallel runs staging one fixed name failed with EACCES).
    digest = hashlib.sha256(WORKER.read_bytes()).hexdigest()[:12]
    return f".testgen_remote_judge_worker-{digest}.py"


# Reuse one SSH connection for every judge request: a fresh handshake costs
# ~1 s per call (measured over Tailscale), a multiplexed call ~0.2 s, and one
# problem issues 100+ calls.
SSH_OPTIONS = [
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=10",
    "-o",
    "ControlMaster=auto",
    "-o",
    "ControlPath=/tmp/testgen-ssh-%C",
    "-o",
    "ControlPersist=300",
]


class RemoteDockerJudge(DockerJudge):
    def __init__(
        self, build_root: Path, host: str, catalog: RuntimeCatalog | None = None, sandbox_config: Path | None = None
    ):
        super().__init__(build_root, catalog, sandbox_config)
        self.host = host
        self.run_id = hashlib.sha256(str(self.build_root).encode()).hexdigest()[:20]
        self._synced: set[str] = set()
        self._compile_context = threading.local()
        self.remote_worker = _remote_worker_name()
        # "python" suits the Windows OpenSSH judge; Linux hosts often only ship python3.
        self.remote_interpreter = os.environ.get("TESTGEN_REMOTE_PYTHON", "python")

        def remote_python(code: str) -> subprocess.CompletedProcess:
            # The snippet travels on stdin: Windows OpenSSH re-parses argv
            # through cmd.exe, which mangles quoted ``python -c`` code.
            return subprocess.run(
                ["ssh", *SSH_OPTIONS, host, self.remote_interpreter, "-"],
                input=code,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )

        installed = f"import os, sys\nsys.exit(0 if os.path.isfile({self.remote_worker!r}) else 3)\n"
        try:
            if remote_python(installed).returncode:
                # Upload under a private name and rename into place, so no run
                # ever executes a partially written worker.
                partial = f"{self.remote_worker}.{self.run_id}.part"
                staged = subprocess.run(
                    ["scp", "-q", *SSH_OPTIONS, str(WORKER), f"{host}:{partial}"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                if staged.returncode:
                    raise RuntimeError(staged.stderr.strip())
                placed = remote_python(
                    "import os\n"
                    f"try:\n    os.replace({partial!r}, {self.remote_worker!r})\n"
                    "except OSError:\n"
                    f"    os.remove({partial!r})\n"
                )
                # A failed replace means a concurrent run installed the same
                # content-addressed worker first; only its absence is an error.
                if placed.returncode and remote_python(installed).returncode:
                    raise RuntimeError(placed.stderr.strip() or "worker rename failed")
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            raise RuntimeError(f"Cannot stage judge worker on {host}: {exc}") from exc
        self._request({"action": "probe"}, timeout=20)

    def _request(self, payload: dict, *, timeout: int) -> dict:
        payload = {**payload, "run_id": self.run_id}
        try:
            proc = subprocess.run(
                ["ssh", *SSH_OPTIONS, self.host, self.remote_interpreter, self.remote_worker],
                input=json.dumps(payload),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"SSH judge unavailable: {exc}") from exc
        if proc.returncode:
            raise RuntimeError(f"SSH judge failed: {proc.stderr.strip() or proc.stdout.strip()}")
        try:
            response = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Invalid SSH judge response: {proc.stdout[:300]}") from exc
        if "error" in response:
            raise RuntimeError(response["error"])
        return response

    def ensure_images(self, images: list[dict], docker_dir: Path) -> None:
        for image in images:
            dockerfile = docker_dir / image["dockerfile"]
            self._request(
                {"action": "image", "tag": image["tag"], "dockerfile": dockerfile.read_text(encoding="utf-8")},
                timeout=600,
            )

    def compile(self, solution: Solution) -> Result:
        # Mark the single _run issued by DockerJudge.compile so the worker may
        # reuse an identical earlier compile (same source, image and command).
        context = self.__dict__.setdefault("_compile_context", threading.local())
        context.active = True
        try:
            return super().compile(solution)
        finally:
            context.active = False

    def _run(
        self, image: str, source: Path, work: Path, command: str, input_text: str = "", *, timeout: float
    ) -> tuple[int, str, str, bool, bool, int | None]:
        work_key = hashlib.sha256(str(work).encode()).hexdigest()[:20]
        payload = {
            "action": "run",
            "work_key": work_key,
            "image": image,
            "command": command,
            "input": input_text,
            "timeout": timeout,
            "limits": self.limits,
        }
        if getattr(getattr(self, "_compile_context", None), "active", False):
            files = list(source.iterdir())
            if len(files) == 1 and files[0].is_file():
                digest = hashlib.sha256()
                for part in (image, command, files[0].name):
                    digest.update(part.encode("utf-8") + b"\0")
                digest.update(files[0].read_bytes())
                payload["compile_cache_key"] = digest.hexdigest()
        if work_key not in self._synced:
            files = list(source.iterdir())
            if len(files) != 1 or not files[0].is_file():
                return 125, "", "Expected exactly one source file", False, False, None
            payload["source_name"] = files[0].name
            payload["source_b64"] = base64.b64encode(files[0].read_bytes()).decode("ascii")
        try:
            result = self._request(
                payload,
                timeout=timeout
                + self.limits["docker_startup_grace_seconds"]
                + self.limits["container_cleanup_timeout_seconds"]
                + 25,
            )
        except RuntimeError as exc:
            return 125, "", str(exc), False, False, None
        self._synced.add(work_key)
        return (
            result["code"],
            result["out"],
            result["err"],
            result["timed_out"],
            result.get("oom_killed", False),
            result.get("memory_kb"),
        )

    def execute_many(self, solution: Solution, cases: list[tuple[str, str]]) -> list[Result]:
        if not cases:
            return []
        if solution.id not in self._compiled:
            return [Result(solution.id, "INFRA", case_id, stderr="solution not compiled") for case_id, _ in cases]
        work, image, command = self._compiled[solution.id]
        source = work / "source"
        work_key = hashlib.sha256(str(work).encode()).hexdigest()[:20]
        payload = {
            "action": "run_many",
            "work_key": work_key,
            "image": image,
            "command": command,
            "inputs": [value for _, value in cases],
            "timeout": self.limits["run_timeout_seconds"],
            "limits": self.limits,
        }
        if work_key not in self._synced:
            files = list(source.iterdir())
            if len(files) != 1 or not files[0].is_file():
                return [
                    Result(solution.id, "INFRA", case_id, stderr="Expected exactly one source file")
                    for case_id, _ in cases
                ]
            payload["source_name"] = files[0].name
            payload["source_b64"] = base64.b64encode(files[0].read_bytes()).decode("ascii")
        per_case = (
            self.limits["run_timeout_seconds"]
            + self.limits["docker_startup_grace_seconds"]
            + self.limits["container_cleanup_timeout_seconds"]
            + 25
        )
        try:
            runs = self._request(payload, timeout=len(cases) * per_case)["runs"]
            if len(runs) != len(cases):
                raise RuntimeError("Incomplete judge batch response")
        except (KeyError, RuntimeError) as exc:
            return [Result(solution.id, "INFRA", case_id, stderr=str(exc)) for case_id, _ in cases]
        self._synced.add(work_key)
        results = []
        for (case_id, _), run in zip(cases, runs, strict=False):
            code, out, err = run["code"], run["out"], run["err"]
            verdict = (
                "MLE"
                if run.get("oom_killed")
                else "TLE"
                if run["timed_out"]
                else "INFRA"
                if code == 125
                else "PASS"
                if code == 0
                else "RE"
            )
            results.append(Result(solution.id, verdict, case_id, out, err, run.get("memory_kb")))
        return results
