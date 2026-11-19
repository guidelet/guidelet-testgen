"""Smoke tests for an already built C++ judge image on a local Linux engine."""

import subprocess

import pytest

from testgen.infrastructure.online_judge import DockerOnlineJudge

pytestmark = pytest.mark.docker


@pytest.fixture
def judge(tmp_path):
    service = DockerOnlineJudge(tmp_path)
    runtime = next(runtime for runtime in service.catalog.runtimes if runtime.id == "cpp20")
    image = service.catalog.images[runtime.image]["tag"]
    try:
        probe = subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"Local Docker engine unavailable: {exc}")
    if probe.returncode:
        pytest.skip(f"Local image {image} unavailable: {probe.stderr.decode(errors='replace').strip()}")
    return service


@pytest.mark.parametrize(
    ("source", "memory_mb", "expected", "verdict"),
    [
        (
            """#include <fstream>
#include <iostream>
#include <unistd.h>
int main() {
    std::ofstream scratch("/tmp/judge-smoke");
    if (getuid() == 0 || !scratch) return 1;
    std::cout << "ok";
}
""",
            256,
            "ok",
            "AC",
        ),
        (
            '#include <bits/stdc++.h>\nint main() { std::cout << "ok"; }',
            64,
            "ok",
            "AC",
        ),
        (
            """#include <iostream>
__attribute__((noinline)) int recurse(int depth) {
    volatile int value = depth == 0;
    if (depth > 0) value = value + recurse(depth - 1);
    return value;
}
int main() { std::cout << recurse(1000000); }
""",
            128,
            "1",
            "AC",
        ),
        (
            "#include <iostream>\nint main() { std::cout << std::string(200 * 1024, 'x'); }",
            64,
            "x" * (200 * 1024),
            "AC",
        ),
        (
            """#include <cstddef>
int main() {
    constexpr std::size_t size = 96 * 1024 * 1024;
    volatile char *data = new char[size];
    for (std::size_t i = 0; i < size; i += 4096) data[i] = 1;
    delete[] data;
}
""",
            64,
            "",
            "MLE",
        ),
    ],
    ids=["non-root-256-mib", "compile-64-mib", "deep-recursion", "full-200-kib-output", "execution-oom"],
)
def test_cpp_judge(judge, source, memory_mb, expected, verdict):
    result = judge.judge(
        {
            "mode": "ONLINE_JUDGE",
            "language": "cpp20",
            "source": source,
            "timeLimitMs": 5000,
            "memoryLimitMb": memory_mb,
            "checkerType": "EXACT",
            "tests": [{"id": "smoke", "input_text": "", "expected_output": expected}],
        }
    )
    assert result["verdict"] == result["results"][0]["verdict"] == verdict
