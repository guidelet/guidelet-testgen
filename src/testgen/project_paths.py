"""Fixed locations inside the repository checkout.

The package lives at ``<repo>/src/testgen``; configuration, scripts and data
stay at the repository root, so every module resolves them from here instead
of counting ``parents`` on its own.
"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
