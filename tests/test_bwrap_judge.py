"""bwrap (DMOJ-style) judge: verdicts on real programs. Skipped without bwrap/rootfs."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from testgen.domain import Solution

ROOTFS = os.environ.get("TESTGEN_BWRAP_ROOTFS", "")
AVAILABLE = (shutil.which("bwrap") and shutil.which("systemd-run")
             and ROOTFS and Path(ROOTFS, "testgen-judge", "bin").is_dir())


@unittest.skipUnless(AVAILABLE, "needs bwrap, systemd --user and TESTGEN_BWRAP_ROOTFS")
class BwrapJudgeTests(unittest.TestCase):
    def setUp(self):
        from testgen.bwrap_judge import BwrapJudge
        self.tmp = Path(tempfile.mkdtemp())
        self.judge = BwrapJudge(self.tmp / "build")
        self.judge.apply_sandbox_spec({"time_limit_seconds": 1, "memory_limit_mb": 128})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def solution(self, name, language, code, dialect=""):
        ext = {"C++": ".cpp", "Python": ".py", "Java": ".java"}[language]
        path = self.tmp / f"{name}{ext}"
        path.write_text(code)
        return Solution(name, "test", language, path, dialect=dialect)

    def verdict(self, solution, stdin="2 3\n"):
        self.assertEqual(self.judge.compile(solution).verdict, "PASS")
        return self.judge.execute(solution, "c1", stdin)

    def test_cpp_and_python_run_with_image_toolchains(self):
        cpp = self.solution("cpp", "C++", "#include <cstdio>\nint main(){int a,b;"
                            "scanf(\"%d %d\",&a,&b);printf(\"%d\\n\",a+b);}", "C++17")
        self.assertEqual(self.verdict(cpp).actual, "5\n")
        py = self.solution("py", "Python", "a,b=map(int,input().split());print(a*b)", "Python3")
        self.assertEqual(self.verdict(py).actual, "6\n")

    def test_limits_give_tle_mle_re(self):
        tle = self.solution("tle", "Python", "while True: pass", "Python3")
        self.assertEqual(self.verdict(tle).verdict, "TLE")
        mle = self.solution("mle", "Python", "x=bytearray(400*1024*1024);print(len(x))", "Python3")
        self.assertEqual(self.verdict(mle).verdict, "MLE")
        re_ = self.solution("re", "Python", "raise SystemExit(3)", "Python3")
        self.assertEqual(self.verdict(re_).verdict, "RE")

    def test_sandbox_has_no_network_and_readonly_root(self):
        probe = self.solution("probe", "Python", (
            "import socket\ntry:\n socket.create_connection(('1.1.1.1',53),timeout=1);print('net')\n"
            "except OSError:\n print('nonet')\n"
            "try:\n open('/usr/x','w');print('rw')\nexcept OSError:\n print('ro')\n"), "Python3")
        self.assertEqual(self.verdict(probe).actual.split(), ["nonet", "ro"])

    def test_batch_isolates_limits_and_memory_per_test(self):
        prog = self.solution("batch", "Python", (
            "n=int(input())\n"
            "if n==1:\n while True: pass\n"
            "x=bytearray(n*1024*1024)\nx[::4096]=b'1'*len(x[::4096])\nprint(n)\n"), "Python3")
        self.assertEqual(self.judge.compile(prog).verdict, "PASS")
        results = self.judge.execute_many(prog, [("a", "8\n"), ("b", "1\n"),
                                                 ("c", "300\n"), ("d", "60\n")])
        self.assertEqual([r.case_id for r in results], ["a", "b", "c", "d"])
        self.assertEqual([r.verdict for r in results], ["PASS", "TLE", "MLE", "PASS"])
        self.assertEqual(results[3].actual, "60\n")
        self.assertLess(results[0].memory_kb, results[3].memory_kb)
        self.assertGreater(results[3].memory_kb, 60 * 1024)

    def test_time_limit_runs_inside_the_sandbox(self):
        # Sandbox start-up must not count against the solution's time limit.
        cmd = self.judge._sandboxed("testgen-judge:local", self.tmp, self.tmp, "true", 1.0)
        self.assertTrue(cmd.startswith("timeout -s KILL"))
        self.assertLess(cmd.index("bwrap"), cmd.index("timeout -s TERM -k 1s 1s"))
        self.assertEqual(self.judge.WALL_LIMIT_FACTOR, 3.0)

    def test_time_limit_is_cpu_time_not_wall_time(self):
        # Sleeping uses no CPU: 1.5 s of sleep with a 1 s limit passes (wall guard
        # is 3 s); a 1.5 s busy loop is TLE.
        sleeper = self.solution("sleep", "Python", "import time;time.sleep(1.5);print('ok')", "Python3")
        self.assertEqual(self.verdict(sleeper).verdict, "PASS")
        busy = self.solution("busy", "Python",
                             "import time\nt=time.process_time()\nwhile time.process_time()-t<1.5: pass\n",
                             "Python3")
        self.assertEqual(self.verdict(busy).verdict, "TLE")

    def test_wall_guard_without_cpu_use_is_infra_not_tle(self):
        # A program stalled (here: sleeping) past the 3x wall guard while using
        # almost no CPU is a host problem, retried by RetryingJudge, never a TLE.
        stalled = self.solution("stall", "Python", "import time;time.sleep(5)", "Python3")
        self.assertEqual(self.judge.compile(stalled).verdict, "PASS")
        result = self.judge.execute_many(stalled, [("c1", "")])[0]
        self.assertEqual(result.verdict, "INFRA")
        self.assertIn("host stall", result.stderr)

    def test_compile_error_is_ce(self):
        bad = self.solution("bad", "C++", "int main( {", "C++17")
        self.assertEqual(self.judge.compile(bad).verdict, "CE")


if __name__ == "__main__":
    unittest.main()


class BatchResultVerdictTest(unittest.TestCase):
    """_batch_result verdicts from the per-test files; needs no root filesystem."""

    def verdict(self, tmp, rc, usage_usec, events="oom_kill 0\n", err="Killed\n"):
        from testgen.bwrap_judge import BwrapJudge
        judge = object.__new__(BwrapJudge)
        judge.limits = {"stdout_limit_bytes": 1 << 16, "stderr_limit_bytes": 1 << 16}
        stem = Path(tmp) / "0"
        for suffix, text in ((".rc", f"{rc}\n"), (".out", ""), (".err", err),
                             (".events", events), (".peak", "741376\n"),
                             (".cpu", f"usage_usec {usage_usec}\n")):
            Path(f"{stem}{suffix}").write_text(text)
        return judge._batch_result("s", "c", stem, "", 1.0).verdict

    def test_sigkill_with_low_cpu_is_infra_not_re(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.verdict(tmp, 137, 3000), "INFRA")

    def test_sigkill_over_cpu_limit_is_tle(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.verdict(tmp, 137, 2_500_000), "TLE")

    def test_oom_kill_stays_mle(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.verdict(tmp, 137, 3000, events="oom_kill 1\n"), "MLE")

    def test_plain_nonzero_exit_stays_re(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.verdict(tmp, 1, 3000, err="Traceback\n"), "RE")
