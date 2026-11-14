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
        self.assertIn(self.verdict(mle).verdict, {"MLE", "RE"})
        re_ = self.solution("re", "Python", "raise SystemExit(3)", "Python3")
        self.assertEqual(self.verdict(re_).verdict, "RE")

    def test_sandbox_has_no_network_and_readonly_root(self):
        probe = self.solution("probe", "Python", (
            "import socket\ntry:\n socket.create_connection(('1.1.1.1',53),timeout=1);print('net')\n"
            "except OSError:\n print('nonet')\n"
            "try:\n open('/usr/x','w');print('rw')\nexcept OSError:\n print('ro')\n"), "Python3")
        self.assertEqual(self.verdict(probe).actual.split(), ["nonet", "ro"])

    def test_compile_error_is_ce(self):
        bad = self.solution("bad", "C++", "int main( {", "C++17")
        self.assertEqual(self.judge.compile(bad).verdict, "CE")


if __name__ == "__main__":
    unittest.main()
