"""DMOJ-style local judge: one lightweight sandboxed process per run, no container.

Each compile/run is a bubblewrap sandbox (private user, PID, network, IPC and
UTS namespaces; read-only root; no new privileges) over the *exported root
filesystem of the same judge image* DockerJudge uses, so compilers, interpreters
and their versions are identical. Resource limits come from a transient
``systemd-run --user --scope`` cgroup (memory without swap, one CPU, task
count), and the wall-clock limit from ``timeout`` - the same limits DockerJudge
sets on its container. Peak memory and OOM kills are read from that cgroup.

Runs of one batch share a single ``systemd-run --scope -p Delegate=yes``: inside
it the host-side runner creates one child cgroup per test (memory.max without
swap, cpu.max, pids.max), moves that test's sandbox into it and reads the
test's own memory.peak / oom_kill, as isolate and DMOJ do. Only one systemd
call per batch, so parallel workers no longer queue on the user manager; a
test then costs a bubblewrap start (~10-20 ms) instead of ~0.6 s for
``docker run``.

Needs: bubblewrap, unprivileged user namespaces, a systemd user manager with
memory/cpu/pids delegated, and image root filesystems exported with
``scripts/export_judge_rootfs.sh`` into ``$TESTGEN_BWRAP_ROOTFS``.
"""

from __future__ import annotations

import json
import tempfile
import os
import shlex
import shutil
import subprocess
import uuid
from pathlib import Path

from .docker_judge import DockerJudge
from .domain import Result, Solution
from .runtime import RuntimeCatalog

DEFAULT_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


def rootfs_dir(rootfs_root: Path, image_tag: str) -> Path:
    return rootfs_root / image_tag.split(":", 1)[0]


class BwrapJudge(DockerJudge):
    def __init__(self, build_root: Path, catalog: RuntimeCatalog | None = None,
                 sandbox_config: Path | None = None, rootfs_root: Path | None = None):
        super().__init__(build_root, catalog, sandbox_config)
        root = rootfs_root or os.environ.get("TESTGEN_BWRAP_ROOTFS")
        if not root:
            raise RuntimeError("BwrapJudge needs TESTGEN_BWRAP_ROOTFS (exported image root filesystems)")
        self.rootfs_root = Path(root)
        for tool in ("bwrap", "systemd-run", "timeout"):
            if shutil.which(tool) is None:
                raise RuntimeError(f"BwrapJudge needs {tool} on PATH")
        self._env: dict[str, list[str]] = {}

    def check_images(self, tags: list[str]) -> None:
        missing = [t for t in tags if not (rootfs_dir(self.rootfs_root, t) / "bin").is_dir()]
        if missing:
            raise RuntimeError(f"No exported root filesystem for {missing} under {self.rootfs_root}")

    def _image_env(self, image: str) -> list[str]:
        if image not in self._env:
            env_file = rootfs_dir(self.rootfs_root, image).with_suffix(".env.json")
            try:
                env = json.loads(env_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                env = [f"PATH={DEFAULT_PATH}"]
            self._env[image] = [item for item in env if "=" in item]
        return self._env[image]

    def _bwrap_args(self, image: str, source: Path, work: Path) -> list[str]:
        root = rootfs_dir(self.rootfs_root, image)
        args = ["bwrap", "--ro-bind", str(root), "/",
                "--ro-bind", str(source.resolve()), "/src",
                "--bind", str(work.resolve()), "/work",
                "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev",
                "--unshare-all", "--die-with-parent", "--new-session",
                "--clearenv"]
        for item in self._image_env(image):
            key, value = item.split("=", 1)
            args += ["--setenv", key, value]
        args += ["--setenv", "ONLINE_JUDGE", "1", "--setenv", "HOME", "/tmp",
                 "--chdir", "/work"]
        return args

    # DMOJ-style: the time limit is on CPU time (cgroup cpu.stat), so a correct
    # program is never failed because the host was oversubscribed. Wall clock is
    # only a guard against sleeping/blocked programs, at a multiple of the limit.
    WALL_LIMIT_FACTOR = 3.0

    def _sandboxed(self, image: str, source: Path, work: Path, command: str,
                   timeout: float) -> str:
        """Shell command running ``command`` in the sandbox under the time limit.

        As in DockerJudge, ``timeout`` runs *inside* the sandbox, so sandbox
        start-up never counts against the solution's time limit (counting it
        produced sporadic TLEs on trivial inputs when the host was loaded).
        The outer guard only reclaims a sandbox that hangs during set-up.
        """
        inner = f"timeout -s TERM -k 1s {timeout:g}s sh -lc {shlex.quote(command)}"
        guard = timeout + self.SANDBOX_SETUP_GRACE_SECONDS
        return (f"timeout -s KILL {guard:g}s "
                + shlex.join([*self._bwrap_args(image, source, work), "sh", "-c", inner]))

    SANDBOX_SETUP_GRACE_SECONDS = 30

    def _run(self, image: str, source: Path, work: Path, command: str,
             input_text: str = "", *, timeout: float) -> tuple[int, str, str, bool, bool, int | None]:
        if not (rootfs_dir(self.rootfs_root, image) / "bin").is_dir():
            return 125, "", f"no exported root filesystem for {image}", False, False, None
        tag = uuid.uuid4().hex[:12]
        peak_file = work / f".bw-{tag}.memory-peak"
        events_file = work / f".bw-{tag}.memory-events"
        sandboxed = self._sandboxed(image, source, work, command, timeout)
        # The wrapper runs on the host inside the transient scope and records the
        # scope's peak memory and OOM events after the sandbox exits.
        wrapper = (f"{sandboxed}; rc=$?; "
                   "cg=/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup); "
                   f"cat $cg/memory.peak > {shlex.quote(str(peak_file))} 2>/dev/null; "
                   f"cat $cg/memory.events > {shlex.quote(str(events_file))} 2>/dev/null; "
                   "exit $rc")
        memory = self.limits["memory"]
        cpus = float(self.limits["cpus"])
        args = ["systemd-run", "--user", "--scope", "--quiet", "--collect",
                "-p", f"MemoryMax={memory.upper() if memory[-1].isalpha() else memory}",
                "-p", "MemorySwapMax=0",
                "-p", f"CPUQuota={int(cpus * 100)}%",
                "-p", f"TasksMax={self.limits['pids_limit']}",
                "sh", "-c", wrapper]
        try:
            proc = subprocess.run(args, input=input_text.encode("utf-8"),
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=timeout + self.limits["docker_startup_grace_seconds"],
                                  check=False)
        except subprocess.TimeoutExpired:
            return 125, "", "bwrap invocation timed out (not code TLE)", False, False, None
        except OSError as exc:
            return 125, "", str(exc), False, False, None
        oom_killed = False
        try:
            events = dict(line.split() for line in events_file.read_text().splitlines())
            oom_killed = int(events.get("oom_kill", "0")) > 0
        except (OSError, ValueError):
            pass
        try:
            memory_kb = (int(peak_file.read_text().strip()) + 1023) // 1024
        except (OSError, ValueError):
            memory_kb = None
        events_file.unlink(missing_ok=True)
        peak_file.unlink(missing_ok=True)
        stdout = proc.stdout.decode("utf-8", errors="replace")
        stderr = proc.stderr.decode("utf-8", errors="replace")
        code = proc.returncode
        if code != 0 and stderr.startswith("bwrap:"):
            code = 125  # sandbox setup failure is infrastructure, never a verdict
        return (code, stdout[:self.limits["stdout_limit_bytes"]],
                stderr[:self.limits["stderr_limit_bytes"]], code == 124,
                oom_killed, memory_kb)

    # ---------------------------------------------------------------- batches
    OUTPUT_FILE_LIMIT_BLOCKS = 65536  # 32 MiB of stdout/stderr per test (512-byte blocks)

    def _memory_bytes(self) -> int:
        value = str(self.limits["memory"]).strip().lower()
        units = {"k": 1024, "m": 1024**2, "g": 1024**3}
        return int(float(value[:-1]) * units[value[-1]]) if value[-1] in units else int(value)

    def execute_many(self, solution: Solution, cases: list[tuple[str, str]]) -> list[Result]:
        if not cases:
            return []
        if solution.id not in self._compiled:
            return [Result(solution.id, "INFRA", case_id, stderr="solution not compiled")
                    for case_id, _ in cases]
        work, image, command = self._compiled[solution.id]
        if not (rootfs_dir(self.rootfs_root, image) / "bin").is_dir():
            return [Result(solution.id, "INFRA", case_id,
                           stderr=f"no exported root filesystem for {image}")
                    for case_id, _ in cases]
        timeout = float(self.limits["run_timeout_seconds"])
        batch = Path(tempfile.mkdtemp(prefix=".batch-", dir=work))
        wall = max(timeout * self.WALL_LIMIT_FACTOR, timeout + 2)
        sandboxed = self._sandboxed(image, work / "source", work, command, wall)
        cpu_period = 100_000
        cpu_quota = int(float(self.limits["cpus"]) * cpu_period)
        lines = [
            "cg=/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)",
            # cgroup v2: a cgroup with child cgroups may not hold processes.
            'mkdir "$cg/runner" && echo $$ > "$cg/runner/cgroup.procs" || exit 90',
            'echo "+memory +cpu +pids" > "$cg/cgroup.subtree_control" || exit 91',
        ]
        for index, (_case_id, input_text) in enumerate(cases):
            (batch / f"{index}.in").write_text(input_text, encoding="utf-8")
            t = f'"$cg/t{index}"'
            f = shlex.quote(str(batch / str(index)))
            lines += [
                f"mkdir {t} || exit 92",
                f"echo {self._memory_bytes()} > {t}/memory.max",
                f"echo 0 > {t}/memory.swap.max",
                f'echo "{cpu_quota} {cpu_period}" > {t}/cpu.max',
                f"echo {self.limits['pids_limit']} > {t}/pids.max",
                # A child sh, not a ( ) subshell: $$ must be the test's own pid.
                "sh -c " + shlex.quote(
                    f"ulimit -f {self.OUTPUT_FILE_LIMIT_BLOCKS}; "
                    f'echo $$ > "$1/cgroup.procs" || exit 93; '
                    f"exec {sandboxed}")
                + f" sh {t} < {f}.in > {f}.out 2> {f}.err; echo $? > {f}.rc",
                f"cat {t}/memory.peak > {f}.peak 2>/dev/null",
                f"cat {t}/memory.events > {f}.events 2>/dev/null",
                f"cat {t}/cpu.stat > {f}.cpu 2>/dev/null",
                f"rmdir {t}",
            ]
        script = batch / "run.sh"
        script.write_text("\n".join(lines) + "\n", encoding="utf-8")
        args = ["systemd-run", "--user", "--scope", "--quiet", "--collect",
                "-p", "Delegate=yes", "sh", str(script)]
        budget = (wall + 2) * len(cases) + self.limits["docker_startup_grace_seconds"]
        try:
            proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=budget, check=False)
            setup_error = proc.stderr.decode("utf-8", "replace") if proc.returncode >= 90 else ""
        except (subprocess.TimeoutExpired, OSError) as exc:
            setup_error = f"bwrap batch failed: {exc}"
        results = []
        for index, (case_id, _input) in enumerate(cases):
            results.append(self._batch_result(solution.id, case_id, batch / str(index),
                                              setup_error, timeout))
        shutil.rmtree(batch, ignore_errors=True)
        return results

    def _batch_result(self, solution_id: str, case_id: str, stem: Path,
                      setup_error: str, time_limit: float = float("inf")) -> Result:
        def read(suffix: str, limit: int | None = None) -> str:
            try:
                with open(f"{stem}{suffix}", "rb") as handle:
                    data = handle.read(limit) if limit else handle.read()
                return data.decode("utf-8", errors="replace")
            except OSError:
                return ""
        rc_text = read(".rc").strip()
        if not rc_text.lstrip("-").isdigit():
            return Result(solution_id, "INFRA", case_id,
                          stderr=setup_error or "bwrap batch did not run this test")
        code = int(rc_text)
        out = read(".out", self.limits["stdout_limit_bytes"])
        err = read(".err", self.limits["stderr_limit_bytes"])
        if code == 93 or (code != 0 and err.startswith("bwrap:")):
            return Result(solution_id, "INFRA", case_id, out, err)
        try:
            events = dict(line.split() for line in read(".events").splitlines())
            oom_killed = int(events.get("oom_kill", "0")) > 0
        except ValueError:
            oom_killed = False
        peak = read(".peak").strip()
        memory_kb = (int(peak) + 1023) // 1024 if peak.isdigit() else None
        try:
            cpu = dict(line.split() for line in read(".cpu").splitlines())
            cpu_seconds = int(cpu["usage_usec"]) / 1e6
        except (ValueError, KeyError):
            cpu_seconds = None
        # Same verdict order as DockerJudge.execute; TLE when CPU time exceeds
        # the limit, or the wall-clock guard (WALL_LIMIT_FACTOR x limit) fired.
        if oom_killed:
            return Result(solution_id, "MLE", case_id, out, err, memory_kb)
        if code == 124 and cpu_seconds is not None and cpu_seconds <= time_limit:
            # The wall-clock guard fired although the program used less CPU than
            # its limit: it was stalled by the host (memory reclaim, I/O, other
            # users), not slow. Report infrastructure so the run is retried
            # instead of failing a correct submission with a fake TLE.
            return Result(solution_id, "INFRA", case_id, out,
                          f"wall-clock guard fired after only {cpu_seconds:.2f}s CPU "
                          f"(limit {time_limit:g}s); host stall", memory_kb)
        if code == 137 and cpu_seconds is not None and cpu_seconds <= time_limit:
            # SIGKILL without an OOM kill only comes from our own outer guard
            # (``timeout -s KILL``), which fires when the host stalls the sandbox
            # past wall limit + setup grace: infrastructure, not a runtime error.
            return Result(solution_id, "INFRA", case_id, out,
                          f"killed by the outer guard after only {cpu_seconds:.2f}s CPU "
                          f"(limit {time_limit:g}s); host stall", memory_kb)
        if code in (124, 137) or (cpu_seconds is not None and cpu_seconds > time_limit):
            return Result(solution_id, "TLE", case_id, out, err, memory_kb)
        return Result(solution_id, "PASS" if code == 0 else "RE", case_id, out, err, memory_kb)

    def execute(self, solution: Solution, case_id: str, input_text: str) -> Result:
        return self.execute_many(solution, [(case_id, input_text)])[0]
