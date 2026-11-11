"""Run one or more problems through generation, judging, and optional oracle evaluation."""

import subprocess  # noqa: F401  # kept: callers patch main.subprocess to stub the process runner
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Why: lets `python main.py` work from a plain checkout without `pip install -e .`.
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from testgen.application.batch_runner import (  # noqa: E402,F401  # re-exported for tests
    child_cli_args,
    discover_problem_range,
)
from testgen.application.batch_runner import run_batch as _run_batch  # noqa: E402  # needs src on sys.path first
from testgen.application.cli import main  # noqa: E402  # needs src on sys.path first


def run_batch(args, raw_args, parser):
    return _run_batch(args, raw_args, parser, root=ROOT)


if __name__ == "__main__":
    main()
