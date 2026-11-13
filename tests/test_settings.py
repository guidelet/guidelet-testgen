import json
from pathlib import Path

import pytest

from testgen.project_paths import CONFIG_DIR
from testgen.settings import (
    ConfigError,
    load_judge_settings,
    load_oracle_settings,
    load_pipeline_settings,
    load_sandbox_settings,
)


@pytest.mark.parametrize("name", ["pipeline.json", "kaggle.pipeline.json", "pipeline.advance.json"])
def test_shipped_pipeline_configs_validate(name: str) -> None:
    assert load_pipeline_settings(CONFIG_DIR / name)["ollama_url"]


def test_shipped_other_configs_validate() -> None:
    load_judge_settings()
    load_judge_settings(CONFIG_DIR / "kaggle.judge.json")
    load_sandbox_settings()
    load_oracle_settings()


def test_optional_keys_stay_absent(tmp_path: Path) -> None:
    raw = json.loads((CONFIG_DIR / "pipeline.json").read_text(encoding="utf-8"))
    raw.pop("min_total_cases")
    path = tmp_path / "p.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert "min_total_cases" not in load_pipeline_settings(path)


@pytest.mark.parametrize(
    "patch",
    [{"cases_per_round": 0}, {"iterations": 7}, {"cases_per_rnd": 10}, {"claude_effort": "huge"}],
)
def test_invalid_pipeline_config_rejected(tmp_path: Path, patch: dict) -> None:
    raw = json.loads((CONFIG_DIR / "pipeline.json").read_text(encoding="utf-8"))
    raw.update(patch)
    path = tmp_path / "p.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_pipeline_settings(path)


def test_malformed_json_rejected(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_sandbox_settings(path)
