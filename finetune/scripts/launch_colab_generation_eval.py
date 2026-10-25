"""Launch the generation evaluator in a fresh Colab Python subprocess.

``colab exec`` evaluates source inside the long-lived notebook kernel.  A
subprocess is needed after dependency upgrades so newly installed binary
packages (notably torchvision) are discovered without restarting the runtime.
"""

from __future__ import annotations

import os
import subprocess
import sys


required = (
    "EVAL_SCRIPT",
    "EVAL_TEST_FILE",
    "EVAL_ADAPTER_DIR",
    "EVAL_OUTPUT_FILE",
)
missing = [name for name in required if not os.environ.get(name)]
if missing:
    raise RuntimeError("Missing environment variables: " + ", ".join(missing))

command = [
    sys.executable,
    os.environ["EVAL_SCRIPT"],
    "--test-file",
    os.environ["EVAL_TEST_FILE"],
    "--adapter-dir",
    os.environ["EVAL_ADAPTER_DIR"],
    "--output-file",
    os.environ["EVAL_OUTPUT_FILE"],
]
subprocess.run(command, check=True, env=os.environ.copy())
