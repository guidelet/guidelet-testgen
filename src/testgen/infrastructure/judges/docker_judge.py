"""Untrusted solution execution inside a resource-limited, networkless container."""

from __future__ import annotations

import hashlib
import shlex
import shutil
import subprocess
import uuid
from pathlib import Path

from testgen.domain import Judge, Result, Solution
from testgen.runtime import RuntimeCatalog
from testgen.settings import load_sandbox_settings


OUTPUT_LIMIT_MESSAGE = "output limit exceeded"


class DockerJudge(Judge):
    def __init__(self, build_root: Path, catalog: RuntimeCatalog | None = None, sandbox_config: Path | None = None):
        self.build_root = build_root.resolve()
        self.build_root.mkdir(parents=True, exist_ok=True)
        self.run_id = hashlib.sha256(str(self.build_root).encode()).hexdigest()[:20]
        self.catalog = catalog or RuntimeCatalog()
        self.limits = load_sandbox_settings(sandbox_config)
        self._compiled: dict[str, tuple[Path, str, str]] = {}

    def apply_sandbox_spec(self, spec: dict) -> None:
        """Apply bounded per-problem limits extracted before any compilation."""
        time_limit = min(60.0, max(0.1, float(spec["time_limit_seconds"])))
        memory_limit = min(4096, max(32, int(spec["memory_limit_mb"])))
        self.limits["run_timeout_seconds"] = time_limit
        self.limits["memory"] = f"{memory_limit}m"

    def _run(
        self, image: str, source: Path, work: Path, command: str, input_text: str = "", *, timeout: float
    ) -> tuple[int, str, str, bool, bool, int | None]:
        container_name = f"tg-{self.run_id[:10]}-{uuid.uuid4().hex[:12]}"
        peak_file = work / f".{container_name}.memory-peak"
        oom_file = work / f".{container_name}.memory-events"
        wrapped = (
            f"timeout -s TERM -k 1s {timeout:g}s sh -lc {shlex.quote(command)}; "
            "rc=$?; (cat /sys/fs/cgroup/memory.peak 2>/dev/null || "
            "cat /sys/fs/cgroup/memory/memory.max_usage_in_bytes 2>/dev/null) "
            f"> /work/{peak_file.name}; "
            f"cat /sys/fs/cgroup/memory.events > /work/{oom_file.name} 2>/dev/null; "
            "exit $rc"
        )
        args = [
            "docker",
            "run",
            "--name",
            container_name,
            "--label",
            "testgen.owner=Final_TestcaseGenerator",
            "--label",
            f"testgen.run={self.run_id}",
            "-i",
            "--network",
            "none",
            "--read-only",
            "--env",
            "ONLINE_JUDGE=1",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            str(self.limits["pids_limit"]),
            "--memory",
            self.limits["memory"],
            "--memory-swap",
            self.limits["memory"],
            "--cpus",
            self.limits["cpus"],
            "--tmpfs",
            f"/tmp:rw,nosuid,size={self.limits['tmpfs_size']}",
            "--mount",
            f"type=bind,src={source.resolve()},dst=/src,readonly",
            "--mount",
            f"type=bind,src={work.resolve()},dst=/work",
            image,
            "sh",
            "-lc",
            wrapped,
        ]
        try:
            proc = subprocess.run(
                args,
                input=input_text.encode("utf-8"),
                capture_output=True,
                timeout=timeout + self.limits["docker_startup_grace_seconds"],
                check=False,
            )
        except subprocess.TimeoutExpired:
            try:
                cleanup = subprocess.run(
                    ["docker", "rm", "-f", container_name],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=self.limits["container_cleanup_timeout_seconds"],
                )
                detail = cleanup.stderr.strip() or cleanup.stdout.strip()
            except (OSError, subprocess.TimeoutExpired) as exc:
                detail = str(exc)
            return (
                125,
                "",
                f"Docker invocation timed out (not code TLE); cleanup {container_name}: {detail}",
                False,
                False,
                None,
            )
        except OSError as exc:
            return 125, "", str(exc), False, False, None
        inspected = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.OOMKilled}}", container_name],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, check=False, timeout=10)
        oom_killed = inspected.returncode == 0 and inspected.stdout.strip().lower() == "true"
        try:
            events = dict(line.split() for line in oom_file.read_text(encoding="utf-8").splitlines())
            oom_killed = oom_killed or int(events.get("oom_kill", "0")) > 0
        except (OSError, ValueError):
            pass
        oom_file.unlink(missing_ok=True)
        try:
            memory_kb = (int(peak_file.read_text(encoding="utf-8").strip()) + 1023) // 1024
        except (OSError, ValueError):
            memory_kb = None
        peak_file.unlink(missing_ok=True)
        stdout = proc.stdout.decode("utf-8", errors="replace")
        stderr = proc.stderr.decode("utf-8", errors="replace")
        return (
            proc.returncode,
            # One extra character lets execute() detect overflow instead of judging a prefix.
            stdout[: self.limits["stdout_limit_bytes"] + 1],
            stderr[: self.limits["stderr_limit_bytes"]],
            proc.returncode == 124,
            oom_killed,
            memory_kb,
        )

    def compile(self, solution: Solution) -> Result:
        digest = hashlib.sha256(solution.source.read_bytes()).hexdigest()[:16]
        work = self.build_root / f"{solution.id}-{digest}"
        source = work / "source"
        source.mkdir(parents=True, exist_ok=True)
        try:
            runtime = self.catalog.resolve(solution)
        except ValueError as exc:
            return Result(solution.id, "INFRA", stderr=str(exc))
        image = self.catalog.images[runtime.image]["tag"]
        shutil.copyfile(solution.source, source / runtime.source_file)
        compile_command = runtime.compile
        if runtime.language in {"C", "C++"}:
            compiler, separator, arguments = compile_command.partition(" ")
            compile_command = f"{compiler} -DONLINE_JUDGE{separator}{arguments}"
        code, _out, err, timed_out, _oom, _memory = self._run(
            image, source, work, compile_command, timeout=self.limits["compile_timeout_seconds"]
        )
        if timed_out:
            return Result(solution.id, "INFRA", stderr="compile timeout")
        if code == 125:
            return Result(solution.id, "INFRA", stderr=err)
        if code != 0:
            return Result(solution.id, "CE", stderr=err)
        self._compiled[solution.id] = (work, image, runtime.execute)
        return Result(solution.id, "PASS")

    def execute(self, solution: Solution, case_id: str, input_text: str) -> Result:
        if solution.id not in self._compiled:
            return Result(solution.id, "INFRA", case_id, stderr="solution not compiled")
        work, image, command = self._compiled[solution.id]
        code, out, err, timed_out, oom_killed, memory_kb = self._run(
            image, work / "source", work, command, input_text=input_text, timeout=self.limits["run_timeout_seconds"]
        )
        if oom_killed:
            return Result(solution.id, "MLE", case_id, out, err, memory_kb)
        if timed_out:
            return Result(solution.id, "TLE", case_id, out, err, memory_kb)
        if code == 125:
            return Result(solution.id, "INFRA", case_id, out, err, memory_kb)
        if len(out) > self.limits["stdout_limit_bytes"]:
            # Comparing a truncated prefix would accept wrong output (and store wrong expected output).
            return Result(solution.id, "RE", case_id, "", OUTPUT_LIMIT_MESSAGE, memory_kb)
        return Result(solution.id, "PASS" if code == 0 else "RE", case_id, out, err, memory_kb)
