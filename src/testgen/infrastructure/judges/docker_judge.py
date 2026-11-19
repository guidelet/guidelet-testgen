"""Untrusted solution execution inside a resource-limited, networkless container."""

from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import BinaryIO, NamedTuple

from testgen.domain import Judge, Result, Solution
from testgen.runtime import RuntimeCatalog
from testgen.settings import load_sandbox_settings


class ContainerRun(NamedTuple):
    """Outcome of one Docker invocation and its bounded output capture."""

    code: int
    stdout: str
    stderr: str
    timed_out: bool
    oom_killed: bool
    memory_kb: int | None
    output_exceeded: bool = False


def _read_prefix(stream: BinaryIO, limit: int) -> bytes:
    output = bytearray()
    while chunk := stream.read(65536):
        output.extend(chunk[: max(0, limit - len(output))])
    return bytes(output)


def _run_with_output_limits(
    args: list[str], input_text: str, timeout: float, stdout_limit: int, stderr_limit: int
) -> tuple[int, bytes, bytes]:
    stdout_read, stdout_write = os.pipe()
    stderr_read, stderr_write = os.pipe()
    with os.fdopen(stdout_read, "rb") as stdout, os.fdopen(stderr_read, "rb") as stderr, ThreadPoolExecutor(2) as pool:
        with os.fdopen(stdout_write, "wb") as stdout_sink, os.fdopen(stderr_write, "wb") as stderr_sink:
            # Drain both streams while Docker runs so host memory stays bounded and the timeout still governs execution.
            captured_stdout = pool.submit(_read_prefix, stdout, stdout_limit)
            captured_stderr = pool.submit(_read_prefix, stderr, stderr_limit)
            proc = subprocess.run(
                args, input=input_text.encode("utf-8"), stdout=stdout_sink, stderr=stderr_sink, timeout=timeout
            )
        return proc.returncode, captured_stdout.result(), captured_stderr.result()


class DockerJudge(Judge):
    def __init__(
        self,
        build_root: Path,
        catalog: RuntimeCatalog | None = None,
        sandbox_config: Path | None = None,
        *,
        sandbox_settings: dict | None = None,
    ) -> None:
        self.build_root = build_root.resolve()
        self.build_root.mkdir(parents=True, exist_ok=True)
        self.run_id = hashlib.sha256(str(self.build_root).encode()).hexdigest()[:20]
        self.catalog = catalog or RuntimeCatalog()
        self.limits = load_sandbox_settings(sandbox_config) if sandbox_settings is None else sandbox_settings.copy()
        self._compiled: dict[str, tuple[Path, str, str]] = {}

    def _prepare_container_user(self, work: Path) -> str:
        configured = self.limits["container_user"]
        if os.name != "posix":
            return "1000:1000" if configured == "auto" else configured
        host_uid, host_gid = os.getuid(), os.getgid()
        uid, gid = (host_uid, host_gid) if configured == "auto" else map(int, configured.split(":"))
        if uid <= 0 or gid <= 0:
            raise ValueError("Docker judge requires a non-root container_user UID:GID")
        if uid != host_uid:
            if host_uid != 0:
                raise ValueError("Docker judge cannot assign /work to a different UID as a non-root process")
            os.chown(work, uid, gid)
        return f"{uid}:{gid}"

    def apply_sandbox_spec(self, spec: dict) -> None:
        """Apply bounded per-problem limits extracted before any compilation."""
        time_limit = min(60.0, max(0.1, float(spec["time_limit_seconds"])))
        memory_limit = min(4096, max(32, int(spec["memory_limit_mb"])))
        self.limits["run_timeout_seconds"] = time_limit
        self.limits["memory"] = f"{memory_limit}m"

    def _run(
        self,
        image: str,
        source: Path,
        work: Path,
        command: str,
        input_text: str = "",
        *,
        timeout: float,
        memory: str,
        output_limit: int | None = None,
    ) -> ContainerRun:
        try:
            container_user = self._prepare_container_user(work)
        except (OSError, ValueError) as exc:
            return ContainerRun(125, "", str(exc), False, False, None)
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
            "--user",
            container_user,
            "--name",
            container_name,
            "--label",
            "testgen.owner=Final_TestcaseGenerator",
            "--label",
            f"testgen.run={self.run_id}",
            "-i",
            "--network",
            "none",
            "--log-driver",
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
            memory,
            "--memory-swap",
            memory,
            "--cpus",
            self.limits["cpus"],
            "--tmpfs",
            f"/tmp:rw,nosuid,mode=1777,size={self.limits['tmpfs_size']}",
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
            code, stdout, stderr = _run_with_output_limits(
                args,
                input_text,
                timeout + self.limits["docker_startup_grace_seconds"],
                self.limits["stdout_limit_bytes"] if output_limit is None else output_limit + 1,
                self.limits["stderr_limit_bytes"],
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
            return ContainerRun(
                125,
                "",
                f"Docker invocation timed out (not code TLE); cleanup {container_name}: {detail}",
                False,
                False,
                None,
            )
        except OSError as exc:
            return ContainerRun(125, "", str(exc), False, False, None)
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
        output_exceeded = output_limit is not None and len(stdout) > output_limit
        return ContainerRun(
            code,
            (stdout[: self.limits["stdout_limit_bytes"]] if output_exceeded else stdout).decode(
                "utf-8", errors="replace"
            ),
            stderr.decode("utf-8", errors="replace"),
            code == 124,
            oom_killed,
            memory_kb,
            output_exceeded,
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
        staged_file = source / runtime.source_file
        shutil.copyfile(solution.source, staged_file)
        if os.name == "posix" and os.getuid() == 0:
            source.chmod(0o755)
            staged_file.chmod(0o644)
        compile_command = runtime.compile
        if runtime.language in {"C", "C++"}:
            compiler, separator, arguments = compile_command.partition(" ")
            compile_command = f"{compiler} -DONLINE_JUDGE{separator}{arguments}"
        run = self._run(
            image,
            source,
            work,
            compile_command,
            timeout=self.limits["compile_timeout_seconds"],
            memory=self.limits["compile_memory"],
        )
        if run.oom_killed:
            return Result(solution.id, "INFRA", stderr="compile OOM")
        if run.timed_out:
            return Result(solution.id, "INFRA", stderr="compile timeout")
        if run.code == 125:
            return Result(solution.id, "INFRA", stderr=run.stderr)
        if run.code != 0:
            return Result(solution.id, "CE", stderr=run.stderr)
        self._compiled[solution.id] = (work, image, runtime.execute)
        return Result(solution.id, "PASS")

    def execute(self, solution: Solution, case_id: str, input_text: str) -> Result:
        if solution.id not in self._compiled:
            return Result(solution.id, "INFRA", case_id, stderr="solution not compiled")
        work, image, command = self._compiled[solution.id]
        run = self._run(
            image,
            work / "source",
            work,
            f"ulimit -s unlimited && {command}",
            input_text=input_text,
            timeout=self.limits["run_timeout_seconds"],
            memory=self.limits["memory"],
            output_limit=self.limits["output_limit_bytes"],
        )
        return self._execution_result(solution.id, case_id, run)

    @staticmethod
    def _execution_result(solution_id: str, case_id: str, run: ContainerRun) -> Result:
        if run.output_exceeded:
            verdict = "OLE"
        elif run.oom_killed:
            verdict = "MLE"
        elif run.code == 125:
            verdict = "INFRA"
        elif run.timed_out:
            verdict = "TLE"
        else:
            verdict = "PASS" if run.code == 0 else "RE"
        return Result(solution_id, verdict, case_id, run.stdout, run.stderr, run.memory_kb)
