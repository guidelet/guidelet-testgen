"""DMOJ-style local judge: one lightweight sandboxed process per run, no container.

Each compile/run is a bubblewrap sandbox (private user, PID, network, IPC and
UTS namespaces; read-only root; no new privileges) over the *exported root
filesystem of the same judge image* DockerJudge uses, so compilers, interpreters
and their versions are identical. Resource limits come from a transient
``systemd-run --user --scope`` cgroup (memory without swap, one CPU, task
count), and the wall-clock limit from ``timeout`` - the same limits DockerJudge
sets on its container. Peak memory and OOM kills are read from that cgroup.

Starting a run costs ~0.05-0.1 s instead of ~0.6 s for ``docker run``, which
dominates judging time when a suite runs against hundreds of submissions.

Needs: bubblewrap, unprivileged user namespaces, a systemd user manager with
memory/cpu/pids delegated, and image root filesystems exported with
``scripts/export_judge_rootfs.sh`` into ``$TESTGEN_BWRAP_ROOTFS``.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import uuid
from pathlib import Path

from .docker_judge import DockerJudge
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

    def _run(self, image: str, source: Path, work: Path, command: str,
             input_text: str = "", *, timeout: float) -> tuple[int, str, str, bool, bool, int | None]:
        if not (rootfs_dir(self.rootfs_root, image) / "bin").is_dir():
            return 125, "", f"no exported root filesystem for {image}", False, False, None
        tag = uuid.uuid4().hex[:12]
        peak_file = work / f".bw-{tag}.memory-peak"
        events_file = work / f".bw-{tag}.memory-events"
        sandboxed = shlex.join([*self._bwrap_args(image, source, work), "sh", "-lc", command])
        # The wrapper runs on the host inside the transient scope: it applies the
        # wall-clock limit, then records the scope's peak memory and OOM events.
        wrapper = (f"timeout -s TERM -k 1s {timeout:g}s {sandboxed}; rc=$?; "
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
