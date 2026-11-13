"""Small JSON-over-stdin worker used by :mod:`testgen.remote_judge`.

The worker intentionally depends only on the Python standard library so it can
be copied to a fresh Linux judge host.  Each invocation handles one request and
prints one JSON response.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

OWNER_LABEL = "testgen.owner=Final_TestcaseGenerator"
# Images built by this worker carry the sha256 of their Dockerfile, so a later
# run can reuse them without calling `docker build` (which, under Docker
# Desktop over SSH, can fail resolving registry credentials).
DOCKERFILE_LABEL = "testgen.dockerfile.sha256"
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def run_command(args: list[str], *, input_text: str = "", timeout: float = 30) -> dict:
    """Run a command and return a bounded, JSON-serializable result."""
    try:
        proc = subprocess.run(
            args,
            input=input_text.encode("utf-8"),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        return {
            "code": proc.returncode,
            "out": proc.stdout.decode("utf-8", errors="replace"),
            "err": proc.stderr.decode("utf-8", errors="replace"),
            "timed_out": proc.returncode == 124,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "code": -1,
            "out": (exc.stdout or b"").decode("utf-8", errors="replace"),
            "err": (exc.stderr or b"").decode("utf-8", errors="replace") or "wall timeout",
            "timed_out": True,
        }
    except OSError as exc:
        return {"code": 125, "out": "", "err": str(exc), "timed_out": False}


def _required_id(request: dict, key: str) -> str:
    value = request.get(key)
    if not isinstance(value, str) or not SAFE_ID.fullmatch(value):
        raise ValueError(f"Invalid {key}")
    return value


def _work_paths(request: dict) -> tuple[Path, Path, Path]:
    run_id = _required_id(request, "run_id")
    work_key = _required_id(request, "work_key")
    root = Path(tempfile.gettempdir()) / "testgen-remote-judge" / run_id / "build" / work_key
    source = root / "source"
    source.mkdir(parents=True, exist_ok=True)
    return root, source, root


def _stage_source(request: dict, source: Path) -> None:
    encoded = request.get("source_b64")
    if encoded is None:
        if not any(source.iterdir()):
            raise ValueError("Source was not staged")
        return
    name = request.get("source_name")
    if not isinstance(name, str) or Path(name).name != name or name in {".", ".."}:
        raise ValueError("Invalid source_name")
    try:
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid source_b64") from exc
    if len(content) > 4 * 1024 * 1024:
        raise ValueError("Source file is too large")
    for existing in source.iterdir():
        if existing.is_file() and existing.name != name:
            existing.unlink()
    (source / name).write_bytes(content)


def _container_args(request: dict, source: Path, work: Path, input_index: int = 0,
                    *, command_timeout: float | None = None) -> tuple[list[str], str, float]:
    limits = request.get("limits") or {}
    timeout = max(0.1, min(float(request.get("timeout", 5)), 120.0))
    if command_timeout is not None:
        # Batch runner: per-input timeouts are enforced inside the container.
        timeout = max(0.1, float(command_timeout))
    run_id = _required_id(request, "run_id")
    image = request.get("image")
    command = request.get("command")
    if not isinstance(image, str) or not image or not isinstance(command, str) or not command:
        raise ValueError("Invalid image or command")
    container = f"tg-{run_id[:10]}-{input_index:04d}-{uuid.uuid4().hex[:8]}"
    peak_name = f".{container}.memory-peak"
    oom_name = f".{container}.memory-events"
    wrapped = (
        f"timeout -s TERM -k 1s {timeout:g}s sh -lc {shlex.quote(command)}; "
        "rc=$?; (cat /sys/fs/cgroup/memory.peak 2>/dev/null || "
        "cat /sys/fs/cgroup/memory/memory.max_usage_in_bytes 2>/dev/null) "
        f"> /work/{peak_name}; "
        f"cat /sys/fs/cgroup/memory.events > /work/{oom_name} 2>/dev/null; "
        "exit $rc"
    )
    args = [
        "docker",
        "run",
        "--name",
        container,
        "--label",
        OWNER_LABEL,
        "--label",
        f"testgen.run={run_id}",
        "-i",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        str(limits.get("pids_limit", 64)),
        "--memory",
        str(limits.get("memory", "512m")),
        "--memory-swap",
        str(limits.get("memory", "512m")),
        "--cpus",
        str(limits.get("cpus", "1")),
        "--tmpfs",
        f"/tmp:rw,nosuid,size={limits.get('tmpfs_size', '32m')}",
        "--mount",
        f"type=bind,src={source.resolve()},dst=/src,readonly",
        "--mount",
        f"type=bind,src={work.resolve()},dst=/work",
        image,
        "sh",
        "-lc",
        wrapped,
    ]
    if os.name == "posix":
        args[2:2] = ["--user", f"{os.getuid()}:{os.getgid()}"]
    grace = max(1.0, min(float(limits.get("docker_startup_grace_seconds", 30)), 120.0))
    return args, container, timeout + grace


def _run_one(request: dict, source: Path, work: Path, input_text: str, index: int) -> dict:
    args, container, wall_timeout = _container_args(request, source, work, index)
    result = run_command(args, input_text=input_text, timeout=wall_timeout)
    limits = request.get("limits") or {}
    if result["timed_out"] and result["code"] == -1:
        cleanup = run_command(
            ["docker", "rm", "-f", container],
            timeout=max(1.0, min(float(limits.get("container_cleanup_timeout_seconds", 15)), 60.0)),
        )
        detail = cleanup["err"].strip() or cleanup["out"].strip()
        return {
            "code": 125,
            "out": "",
            "err": f"Docker invocation timed out; cleanup {container}: {detail}",
            "timed_out": False,
        }
    inspected = run_command(["docker", "inspect", "--format", "{{.State.OOMKilled}}", container], timeout=10)
    run_command(["docker", "rm", "-f", container], timeout=10)
    result["oom_killed"] = inspected["code"] == 0 and inspected["out"].strip().lower() == "true"
    oom_path = work / f".{container}.memory-events"
    try:
        events = dict(line.split() for line in oom_path.read_text(encoding="utf-8").splitlines())
        result["oom_killed"] = result["oom_killed"] or int(events.get("oom_kill", "0")) > 0
    except (OSError, ValueError):
        pass
    oom_path.unlink(missing_ok=True)
    peak_path = work / f".{container}.memory-peak"
    try:
        result["memory_kb"] = (int(peak_path.read_text(encoding="utf-8").strip()) + 1023) // 1024
    except (OSError, ValueError):
        result["memory_kb"] = None
    peak_path.unlink(missing_ok=True)
    result["out"] = result["out"][: int(limits.get("stdout_limit_bytes", 65536))]
    result["err"] = result["err"][: int(limits.get("stderr_limit_bytes", 8192))]
    return result


# Runs inside the judge container (Python 2.7 or 3). Each input gets the same
# treatment as one `docker run`: its own process group, `timeout -s TERM -k 1s`
# semantics (exit 124), OOM detection from the cgroup oom_kill counter, and a
# clean /tmp plus removal of files the program created in /work.
BATCH_RUNNER = r"""
import json, os, signal, subprocess, sys, time
W = os.environ.get("TG_WORK", "/work")
T = os.environ.get("TG_TMP", "/tmp")
B = W + "/.tg_batch"
cfg = json.load(open(B + "/cfg.json"))
def oom():
    try:
        for line in open("/sys/fs/cgroup/memory.events"):
            k, v = line.split()
            if k == "oom_kill":
                return int(v)
    except Exception:
        pass
    try:
        return int(open("/sys/fs/cgroup/memory/memory.oom_control").read().split("oom_kill ")[1].split()[0])
    except Exception:
        return 0
def wipe(path, keep):
    for name in os.listdir(path):
        if name in keep:
            continue
        subprocess.call(["rm", "-rf", os.path.join(path, name)])
work_keep = set(os.listdir(W))
results = []
for i in range(cfg["n"]):
    wipe(T, ())
    before = oom()
    fin = open(B + "/%d.in" % i, "rb")
    fout = open(B + "/%d.out" % i, "wb")
    ferr = open(B + "/%d.err" % i, "wb")
    proc = subprocess.Popen(["sh", "-lc", cfg["command"]], stdin=fin, stdout=fout,
                            stderr=ferr, preexec_fn=os.setsid, close_fds=True)
    deadline = time.time() + cfg["timeout"]
    timed_out = False
    term_at = None
    while True:
        pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
        if pid:
            break
        now = time.time()
        if term_at is None and now >= deadline:
            timed_out = True
            term_at = now
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                pass
        elif term_at is not None and now >= term_at + 1.0:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            pid, status, usage = os.wait4(proc.pid, 0)
            break
        time.sleep(0.002)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    for f in (fin, fout, ferr):
        f.close()
    if timed_out:
        code = 124
    elif os.WIFSIGNALED(status):
        code = 128 + os.WTERMSIG(status)
    else:
        code = os.WEXITSTATUS(status)
    results.append({"code": code, "timed_out": timed_out,
                    "oom_killed": oom() > before, "memory_kb": usage.ru_maxrss})
    wipe(W, work_keep)
json.dump(results, open(B + "/results.json", "w"))
"""


def _run_batch(request: dict, source: Path, work: Path, inputs: list[str]) -> list[dict] | None:
    """Judge all inputs in one container; None means fall back to per-input runs."""
    limits = request.get("limits") or {}
    per_input = max(0.1, min(float(request.get("timeout", 5)), 120.0))
    batch_dir = work / ".tg_batch"
    shutil.rmtree(batch_dir, ignore_errors=True)
    batch_dir.mkdir(parents=True, exist_ok=True)
    (batch_dir / "runner.py").write_text(BATCH_RUNNER, encoding="utf-8")
    (batch_dir / "cfg.json").write_text(json.dumps({
        "n": len(inputs), "timeout": per_input, "command": request.get("command"),
    }), encoding="utf-8")
    for index, value in enumerate(inputs):
        (batch_dir / f"{index}.in").write_bytes(value.encode("utf-8"))
    runner = ("if command -v python3 >/dev/null 2>&1; then exec python3 /work/.tg_batch/runner.py; "
              "elif command -v python >/dev/null 2>&1; then exec python /work/.tg_batch/runner.py; "
              "else exit 127; fi")
    total = len(inputs) * (per_input + 1.5) + 10
    args, container, wall_timeout = _container_args(
        {**request, "command": runner}, source, work, 0, command_timeout=total)
    result = run_command(args, timeout=wall_timeout)
    run_command(["docker", "rm", "-f", container], timeout=10)
    for name in (f".{container}.memory-peak", f".{container}.memory-events"):
        (work / name).unlink(missing_ok=True)
    try:
        rows = json.loads((batch_dir / "results.json").read_text(encoding="utf-8"))
        if not isinstance(rows, list) or len(rows) != len(inputs):
            raise ValueError("incomplete batch results")
    except (OSError, ValueError):
        shutil.rmtree(batch_dir, ignore_errors=True)
        return None  # no Python in the image or runner failure: per-input path
    runs = []
    out_limit = int(limits.get("stdout_limit_bytes", 65536))
    err_limit = int(limits.get("stderr_limit_bytes", 8192))
    for index, row in enumerate(rows):
        out = (batch_dir / f"{index}.out").read_bytes().decode("utf-8", errors="replace")
        err = (batch_dir / f"{index}.err").read_bytes().decode("utf-8", errors="replace")
        runs.append({
            "code": int(row["code"]), "out": out[:out_limit], "err": err[:err_limit],
            "timed_out": bool(row["timed_out"]), "oom_killed": bool(row["oom_killed"]),
            "memory_kb": int(row["memory_kb"]) if row.get("memory_kb") is not None else None,
        })
    shutil.rmtree(batch_dir, ignore_errors=True)
    return runs


def _run_compile_cached(request: dict, source: Path, work: Path, key: str) -> dict:
    """Reuse a compile result keyed by sha256(source, image, compile command).

    The oracle pool of a problem is identical for every arm and replicate, so
    its submissions were recompiled on every run. Deterministic outcomes
    (success or compile error) are cached with the produced build files;
    INFRA (125) and timeouts are never cached.
    """
    cache_root = Path(tempfile.gettempdir()) / "testgen-remote-judge" / "compile-cache"
    entry = cache_root / key
    marker = entry / "result.json"
    if marker.is_file():
        try:
            result = json.loads(marker.read_text(encoding="utf-8"))
            for item in (entry / "files").iterdir():
                target = work / item.name
                if item.is_dir():
                    shutil.copytree(item, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, target)
            return {**result, "compile_cached": True}
        except (OSError, ValueError):
            pass
    result = _run_one(request, source, work, "", 0)
    if result["code"] == 125 or result["timed_out"]:
        return result
    staging = cache_root / f".{key}.{uuid.uuid4().hex}"
    try:
        (staging / "files").mkdir(parents=True)
        for item in work.iterdir():
            if item.name == "source" or item.name.startswith("."):
                continue
            if item.is_dir():
                shutil.copytree(item, staging / "files" / item.name)
            else:
                shutil.copy2(item, staging / "files" / item.name)
        (staging / "result.json").write_text(json.dumps({
            key_name: result[key_name]
            for key_name in ("code", "out", "err", "timed_out", "oom_killed", "memory_kb")
            if key_name in result
        }), encoding="utf-8")
        os.replace(staging, entry)
    except OSError:
        pass  # another run cached it first, or the cache is unavailable
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return result


def handle(request: dict) -> dict:
    action = request.get("action")
    if action == "probe":
        probe = run_command(["docker", "version", "--format", "{{.Server.Version}}"], timeout=15)
        if probe["code"]:
            raise RuntimeError(probe["err"].strip() or "Docker is unavailable")
        return {"ok": True, "docker": probe["out"].strip()}
    if action == "image":
        _required_id(request, "run_id")
        tag, dockerfile = request.get("tag"), request.get("dockerfile")
        if not isinstance(tag, str) or not tag or not isinstance(dockerfile, str):
            raise ValueError("Invalid image request")
        digest = hashlib.sha256(dockerfile.encode("utf-8")).hexdigest()
        existing = run_command(
            ["docker", "image", "inspect", "--format",
             "{{index .Config.Labels \"" + DOCKERFILE_LABEL + "\"}}", tag], timeout=15)
        if existing["code"] == 0 and existing["out"].strip() == digest:
            return {"ok": True, "cached": True}
        root = Path(tempfile.gettempdir()) / "testgen-remote-judge" / request["run_id"] / "images"
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"Dockerfile-{uuid.uuid4().hex}"
        path.write_text(dockerfile, encoding="utf-8")
        try:
            result = run_command(["docker", "build", "-t", tag, "--label",
                                  f"{DOCKERFILE_LABEL}={digest}", "-f", str(path), str(root)],
                                 timeout=600)
        finally:
            path.unlink(missing_ok=True)
        if result["code"]:
            raise RuntimeError(result["err"].strip() or result["out"].strip())
        return {"ok": True}
    if action not in {"run", "run_many"}:
        raise ValueError("Unknown action")
    _root, source, work = _work_paths(request)
    _stage_source(request, source)
    if action == "run":
        cache_key = request.get("compile_cache_key")
        if isinstance(cache_key, str) and re.fullmatch(r"[0-9a-f]{64}", cache_key):
            return _run_compile_cached(request, source, work, cache_key)
        return _run_one(request, source, work, str(request.get("input", "")), 0)
    inputs = request.get("inputs")
    if not isinstance(inputs, list) or len(inputs) > 1000 or not all(isinstance(item, str) for item in inputs):
        raise ValueError("Invalid inputs")
    if len(inputs) > 1:
        batched = _run_batch(request, source, work, inputs)
        if batched is not None:
            return {"runs": batched}
    return {"runs": [_run_one(request, source, work, value, index) for index, value in enumerate(inputs)]}


def main() -> int:
    try:
        request = json.load(sys.stdin)
        response = handle(request)
    except Exception as exc:  # keep the transport response machine-readable
        response = {"error": f"{type(exc).__name__}: {exc}"}
    # ASCII-only: a non-multiplexed Windows SSH session gives stdout the
    # console code page (cp1252), which cannot encode U+FFFD and other
    # characters that program output may contain.
    json.dump(response, sys.stdout, ensure_ascii=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
