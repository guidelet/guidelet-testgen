import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finetune" / "scripts"))

import write_training_report as report_mod  # noqa: E402


def test_report_records_data_hashes_model_revision_and_metrics(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "train.jsonl").write_text('{"a":1}\n{"a":2}\n', encoding="utf-8")
    (data / "validation.jsonl").write_text('{"a":3}\n', encoding="utf-8")
    (data / "dataset_manifest.json").write_text(json.dumps(
        {"dataset_version": "serving-sft-v2", "sample_count": 3}), encoding="utf-8")
    run = tmp_path / "run"
    (run / "checkpoint-2").mkdir(parents=True)
    (run / "run_config.json").write_text(json.dumps(
        {"model_id": "org/model", "model_revision": None, "model_family": "qwen2",
         "lora": {"r": 16, "alpha": 32, "dropout": 0.05}, "train_rows": 2}), encoding="utf-8")
    (run / "final_metrics.json").write_text(json.dumps({"eval_loss": 0.5}), encoding="utf-8")
    (run / "checkpoint-2" / "trainer_state.json").write_text(json.dumps(
        {"global_step": 2, "log_history": [{"step": 2, "eval_loss": 0.5}]}), encoding="utf-8")
    hub = tmp_path / "hf" / "hub" / "models--org--model" / "refs"
    hub.mkdir(parents=True)
    (hub / "main").write_text("a" * 40, encoding="utf-8")
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    (tmp_path / "SOURCE_COMMIT").write_text("deadbeef\n", encoding="utf-8")

    report = report_mod.build_report(run, data / "train.jsonl", data / "validation.jsonl",
                                     data / "dataset_manifest.json", tmp_path, {"purpose": "smoke"})

    assert report["status"] == "completed"
    assert report["model"]["resolved_revision"] == "a" * 40
    assert report["data"]["train_lines"] == 2 and len(report["data"]["train_sha256"]) == 64
    assert report["data"]["manifest_summary"]["sample_count"] == 3
    assert report["results"]["eval_history"] == [{"step": 2, "eval_loss": 0.5}]
    assert report["environment"]["code_commit"] == "deadbeef"
    text = report_mod.render_markdown(report)
    assert "org/model" in text and "| 2 | 0.5000 |" in text and "purpose: smoke" in text


def test_report_marks_incomplete_run(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "run_config.json").write_text(json.dumps({"model_id": "org/model"}), encoding="utf-8")
    report = report_mod.build_report(run, tmp_path / "missing.jsonl", tmp_path / "missing.jsonl",
                                     None, tmp_path, {})
    assert report["status"] == "incomplete"
    assert report["data"]["train_sha256"] is None
    report_mod.render_markdown(report)
