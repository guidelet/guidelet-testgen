"""Regenerate checked-in JSON Schemas used for constrained LLM decoding."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from testgen.structured_output import SCHEMA_MODELS, schema_output_path


def main() -> None:
    for task_name, model in sorted(SCHEMA_MODELS.items()):
        path = schema_output_path(ROOT, task_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
