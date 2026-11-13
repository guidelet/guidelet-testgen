"""Remote transport tests that do not require Docker or SSH."""

import base64
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import remote_judge_worker as worker
from testgen.remote_judge import RemoteDockerJudge


class RemoteJudgeTests(TestCase):
    def test_worker_runs_with_isolated_mounts_and_source(self):
        with TemporaryDirectory() as directory, patch.object(worker.tempfile, "gettempdir", return_value=directory):
            calls = []

            def fake_run(args, **kwargs):
                calls.append((args, kwargs))
                return {"code": 0, "out": "answer\n", "err": "", "timed_out": False}

            request = {
                "action": "run",
                "run_id": "a" * 20,
                "work_key": "b" * 20,
                "source_name": "main.py",
                "source_b64": base64.b64encode(b"print(1)\n").decode(),
                "image": "test:local",
                "command": "python3 /src/main.py",
                "input": "1\n",
                "timeout": 5,
                "limits": {
                    "pids_limit": 64,
                    "memory": "512m",
                    "cpus": "1",
                    "tmpfs_size": "32m",
                    "stdout_limit_bytes": 65536,
                    "stderr_limit_bytes": 8192,
                    "docker_startup_grace_seconds": 30,
                    "container_cleanup_timeout_seconds": 15,
                },
            }
            with patch.object(worker, "run_command", side_effect=fake_run):
                result = worker.handle(request)
            self.assertEqual(result["out"], "answer\n")
            self.assertEqual(calls[0][1]["input_text"], "1\n")
            self.assertIn("--network", calls[0][0])
            self.assertIn("none", calls[0][0])
            self.assertIn("--label", calls[0][0])
            self.assertIn("timeout", calls[0][0][-1])
            self.assertTrue(
                (
                    Path(directory) / "testgen-remote-judge" / ("a" * 20) / "build" / ("b" * 20) / "source" / "main.py"
                ).exists()
            )

    def test_client_sends_source_once(self):
        with TemporaryDirectory() as directory:
            work = Path(directory) / "build"
            source = work / "source"
            source.mkdir(parents=True)
            (source / "main.py").write_text("print(1)\n")
            judge = RemoteDockerJudge.__new__(RemoteDockerJudge)
            judge.limits = {
                "stdout_limit_bytes": 65536,
                "stderr_limit_bytes": 8192,
                "docker_startup_grace_seconds": 30,
                "container_cleanup_timeout_seconds": 15,
            }
            judge._synced = set()
            sent = []

            def request(payload, *, timeout):
                sent.append(payload)
                return {"code": 0, "out": "1\n", "err": "", "timed_out": False}

            judge._request = request
            judge._run("test:local", source, work, "python3 /src/main.py", timeout=5)
            judge._run("test:local", source, work, "python3 /src/main.py", timeout=5)
            self.assertIn("source_b64", sent[0])
            self.assertNotIn("source_b64", sent[1])

    def test_worker_cleans_exact_container_on_docker_timeout(self):
        with TemporaryDirectory() as directory, patch.object(worker.tempfile, "gettempdir", return_value=directory):
            calls = []

            def fake_run(args, **kwargs):
                calls.append(args)
                if args[:3] == ["docker", "rm", "-f"]:
                    return {"code": 0, "out": args[3], "err": "", "timed_out": False}
                return {"code": -1, "out": "", "err": "wall timeout", "timed_out": True}

            request = {
                "action": "run",
                "run_id": "a" * 20,
                "work_key": "b" * 20,
                "source_name": "main.py",
                "source_b64": base64.b64encode(b"print(1)\n").decode(),
                "image": "test:local",
                "command": "python3 /src/main.py",
                "input": "1\n",
                "timeout": 5,
                "limits": {
                    "pids_limit": 64,
                    "memory": "512m",
                    "cpus": "1",
                    "tmpfs_size": "32m",
                    "stdout_limit_bytes": 65536,
                    "stderr_limit_bytes": 8192,
                    "docker_startup_grace_seconds": 30,
                    "container_cleanup_timeout_seconds": 15,
                },
            }
            with patch.object(worker, "run_command", side_effect=fake_run):
                result = worker.handle(request)
            self.assertEqual(result["code"], 125)
            self.assertFalse(result["timed_out"])
            self.assertEqual(calls[1][:3], ["docker", "rm", "-f"])
            self.assertEqual(calls[0][calls[0].index("--name") + 1], calls[1][3])

    def test_worker_falls_back_to_individual_containers_without_batch_results(self):
        with TemporaryDirectory() as directory, patch.object(worker.tempfile, "gettempdir", return_value=directory):
            inputs = []

            def fake_run(args, **kwargs):
                if args[:2] != ["docker", "run"]:
                    return {"code": 0, "out": "false", "err": "", "timed_out": False}
                if "input_text" not in kwargs:  # batch container: no Python here
                    return {"code": 127, "out": "", "err": "", "timed_out": False}
                inputs.append(kwargs["input_text"])
                return {"code": 0, "out": kwargs["input_text"], "err": "", "timed_out": False}

            request = {
                "action": "run_many",
                "run_id": "a" * 20,
                "work_key": "b" * 20,
                "source_name": "main.py",
                "source_b64": base64.b64encode(b"print(1)\n").decode(),
                "image": "test:local",
                "command": "python3 /src/main.py",
                "inputs": ["1\n", "2\n"],
                "timeout": 5,
                "limits": {
                    "pids_limit": 64,
                    "memory": "512m",
                    "cpus": "1",
                    "tmpfs_size": "32m",
                    "stdout_limit_bytes": 65536,
                    "stderr_limit_bytes": 8192,
                    "docker_startup_grace_seconds": 30,
                    "container_cleanup_timeout_seconds": 15,
                },
            }
            with patch.object(worker, "run_command", side_effect=fake_run):
                result = worker.handle(request)
            self.assertEqual(inputs, ["1\n", "2\n"])
            self.assertEqual([run["out"] for run in result["runs"]], inputs)

    def test_worker_reports_container_oom_as_mle_evidence(self):
        with TemporaryDirectory() as directory, patch.object(worker.tempfile, "gettempdir", return_value=directory):
            request = {
                "action": "run",
                "run_id": "a" * 20,
                "work_key": "b" * 20,
                "source_name": "main.py",
                "source_b64": base64.b64encode(b"print(1)\n").decode(),
                "image": "test:local",
                "command": "python3 /src/main.py",
                "input": "",
                "timeout": 2,
                "limits": {"memory": "64m"},
            }

            def fake_run(args, **kwargs):
                if args[:2] == ["docker", "inspect"]:
                    return {"code": 0, "out": "true\n", "err": "", "timed_out": False}
                if args[:2] == ["docker", "rm"]:
                    return {"code": 0, "out": "", "err": "", "timed_out": False}
                return {"code": 137, "out": "", "err": "", "timed_out": False}

            with patch.object(worker, "run_command", side_effect=fake_run):
                result = worker.handle(request)
            self.assertTrue(result["oom_killed"])
            self.assertIsNone(result["memory_kb"])


class ImageCacheTests(TestCase):
    DOCKERFILE = "FROM debian:bookworm-slim\n"

    def _request(self):
        return {"action": "image", "run_id": "run1", "tag": "judge:local", "dockerfile": self.DOCKERFILE}

    def test_matching_label_skips_docker_build(self):
        digest = worker.hashlib.sha256(self.DOCKERFILE.encode()).hexdigest()
        calls = []

        def fake(args, **kwargs):
            calls.append(args)
            return {"code": 0, "out": digest + "\n", "err": "", "timed_out": False}

        with patch.object(worker, "run_command", side_effect=fake):
            result = worker.handle(self._request())
        self.assertEqual(result, {"ok": True, "cached": True})
        self.assertFalse(any("build" in args for args in calls))

    def test_missing_or_stale_image_builds_with_label(self):
        digest = worker.hashlib.sha256(self.DOCKERFILE.encode()).hexdigest()
        calls = []

        def fake(args, **kwargs):
            calls.append(args)
            if "inspect" in args:
                return {"code": 0, "out": "stale\n", "err": "", "timed_out": False}
            return {"code": 0, "out": "", "err": "", "timed_out": False}

        with patch.object(worker, "run_command", side_effect=fake):
            self.assertEqual(worker.handle(self._request()), {"ok": True})
        build = next(args for args in calls if "build" in args)
        self.assertIn(f"{worker.DOCKERFILE_LABEL}={digest}", build)


@unittest.skipUnless(hasattr(os, "setsid"), "the batch runner runs inside a POSIX container")
class BatchRunnerTests(TestCase):
    """Run the in-container batch runner on the host to check its semantics."""

    def _run(self, command, inputs, timeout=1.0):
        import json
        import os
        import subprocess
        import sys

        with TemporaryDirectory() as work, TemporaryDirectory() as tmp:
            batch = Path(work) / ".tg_batch"
            batch.mkdir()
            (batch / "runner.py").write_text(worker.BATCH_RUNNER, encoding="utf-8")
            (batch / "cfg.json").write_text(json.dumps({"n": len(inputs), "timeout": timeout, "command": command}))
            for index, value in enumerate(inputs):
                (batch / f"{index}.in").write_text(value)
            (Path(work) / "main").write_text("binary")
            subprocess.run(
                [sys.executable, str(batch / "runner.py")],
                check=True,
                env={**os.environ, "TG_WORK": work, "TG_TMP": tmp},
            )
            rows = json.loads((batch / "results.json").read_text())
            outs = [(batch / f"{i}.out").read_text() for i in range(len(inputs))]
            left_work = sorted(os.listdir(work))
            left_tmp = os.listdir(tmp)
        return rows, outs, left_work, left_tmp

    def test_each_input_gets_own_exit_code_output_and_timeout(self):
        rows, outs, _, _ = self._run(
            'read x; if [ "$x" = slow ]; then sleep 5; fi; echo "got $x"; exit $((${#x} % 3))',
            ["a\n", "slow\n", "abcd\n"],
            timeout=0.5,
        )
        self.assertEqual([r["timed_out"] for r in rows], [False, True, False])
        self.assertEqual(rows[1]["code"], 124)
        self.assertEqual([rows[0]["code"], rows[2]["code"]], [1, 1])
        self.assertEqual([outs[0], outs[2]], ["got a\n", "got abcd\n"])

    def test_files_created_by_a_run_do_not_leak_to_the_next(self):
        rows, outs, left_work, left_tmp = self._run(
            'if [ -e "$TG_TMP/leak" ] || [ -e "$TG_WORK/leak" ]; then echo seen; fi; '
            'touch "$TG_TMP/leak" "$TG_WORK/leak"; echo done',
            ["1\n", "2\n"],
        )
        self.assertEqual(outs, ["done\n", "done\n"])
        self.assertEqual(left_work, [".tg_batch", "main"])
        self.assertEqual(left_tmp, ["leak"])  # only the last run's file, wiped before next use


class CompileCacheTests(TestCase):
    def test_identical_compile_is_served_from_cache(self):
        with TemporaryDirectory() as directory, patch.object(worker.tempfile, "gettempdir", return_value=directory):
            calls = []

            def fake_run(args, **kwargs):
                if args[:2] == ["docker", "run"]:
                    calls.append(args)
                    work = next(
                        a.split("src=")[1].split(",")[0] for a in args if a.startswith("type=bind") and "dst=/work" in a
                    )
                    Path(work, "main").write_text("binary")
                return {"code": 0, "out": "", "err": "", "timed_out": False}

            def request(work_key):
                return {
                    "action": "run",
                    "run_id": "r" * 20,
                    "work_key": work_key,
                    "source_name": "main.cpp",
                    "source_b64": base64.b64encode(b"int main(){}").decode(),
                    "image": "test:local",
                    "command": "g++ main.cpp",
                    "input": "",
                    "timeout": 5,
                    "compile_cache_key": "a" * 64,
                    "limits": {"stdout_limit_bytes": 65536, "stderr_limit_bytes": 8192},
                }

            with patch.object(worker, "run_command", side_effect=fake_run):
                first = worker.handle(request("k" * 20))
                second = worker.handle(request("j" * 20))
            self.assertEqual(len(calls), 1)
            self.assertNotIn("compile_cached", first)
            self.assertTrue(second["compile_cached"])
            self.assertTrue(
                (Path(directory) / "testgen-remote-judge" / ("r" * 20) / "build" / ("j" * 20) / "main").is_file()
            )


class WorkerTransportTests(TestCase):
    def test_response_survives_a_cp1252_stdout(self):
        import io
        import json

        stdout = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with (
            patch.object(worker, "handle", return_value={"out": "\ufffd\u00e9"}),
            patch("sys.stdin", io.StringIO("{}")),
            patch("sys.stdout", stdout),
        ):
            self.assertEqual(worker.main(), 0)
        stdout.flush()
        self.assertEqual(json.loads(stdout.buffer.getvalue())["out"], "\ufffd\u00e9")


class RemoteInterpreterTests(TestCase):
    def _ssh_commands(self, env):
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            from subprocess import CompletedProcess

            return CompletedProcess(args, 0, "", "")

        with (
            TemporaryDirectory() as directory,
            patch.dict("os.environ", env, clear=False),
            patch("testgen.infrastructure.judges.remote_judge.subprocess.run", side_effect=fake_run),
        ):
            try:
                RemoteDockerJudge(Path(directory) / "build", "judge@host")
            except Exception:
                pass
        return [args for args in calls if args and args[0] == "ssh"]

    def test_default_interpreter_is_python_for_windows_judges(self):
        import os

        env = {k: v for k, v in os.environ.items() if k != "TESTGEN_REMOTE_PYTHON"}
        with patch.dict("os.environ", env, clear=True):
            commands = self._ssh_commands({})
        self.assertTrue(commands and commands[0][-2] == "python")

    def test_interpreter_override_reaches_ssh(self):
        commands = self._ssh_commands({"TESTGEN_REMOTE_PYTHON": "python3"})
        self.assertTrue(commands and commands[0][-2] == "python3")
