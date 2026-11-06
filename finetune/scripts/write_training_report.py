"""Write a self-contained training report next to a QLoRA run.

Reads what ``train_qlora.py`` already saved in ``--run-dir`` (``run_config.json``,
``final_metrics.json`` and the last ``trainer_state.json``) and adds what is
needed to reproduce the run: sha256 of the data files, the dataset manifest,
the code commit, the resolved model revision from the Hugging Face cache, the
library versions and the GPU. Produces ``TRAINING_REPORT.md`` (for humans),
``training_report.json`` (for scripts) and, when matplotlib is installed,
``training_curves.png`` (train/eval loss, learning rate, gradient norm and token
accuracy per step). It never modifies the run itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

LIBRARIES = ("torch", "transformers", "trl", "peft", "bitsandbytes", "accelerate", "datasets")


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _line_count(path: Path) -> int | None:
    if not path.is_file():
        return None
    with path.open("rb") as handle:
        return sum(1 for _ in handle)


def _code_commit(repo_root: Path) -> str | None:
    marker = repo_root / "SOURCE_COMMIT"
    if marker.is_file():
        return marker.read_text(encoding="utf-8").strip() or None
    try:
        return subprocess.run(["git", "-C", str(repo_root), "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def _resolved_revision(model_id: str, requested: str | None) -> str | None:
    """Commit sha the HF cache resolved ``requested`` (default ``main``) to."""
    hf_home = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    hub = Path(os.environ.get("HF_HUB_CACHE", hf_home / "hub"))
    ref = hub / f"models--{model_id.replace('/', '--')}" / "refs" / (requested or "main")
    if ref.is_file():
        return ref.read_text(encoding="utf-8").strip() or None
    if requested and len(requested) == 40:
        return requested
    return None


def _library_versions() -> dict[str, str | None]:
    versions = {}
    for name in LIBRARIES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def _gpu() -> str | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                              "--format=csv,noheader"], check=True, capture_output=True,
                             text=True).stdout.strip()
        return out or None
    except (OSError, subprocess.CalledProcessError):
        return None


def _last_trainer_state(run_dir: Path) -> dict | None:
    states = sorted(run_dir.rglob("trainer_state.json"), key=lambda p: p.stat().st_mtime)
    return _read_json(states[-1]) if states else None


TRAIN_KEYS = ("loss", "learning_rate", "grad_norm", "mean_token_accuracy", "entropy", "num_tokens")
EVAL_KEYS = ("eval_loss", "eval_mean_token_accuracy", "eval_entropy")


def _histories(state: dict) -> tuple[list[dict], list[dict]]:
    """Split ``log_history`` into per-step train rows and eval rows."""
    train, evals = [], []
    for entry in state.get("log_history", []):
        base = {"step": entry.get("step"), "epoch": entry.get("epoch")}
        if "eval_loss" in entry:
            evals.append(base | {k: entry.get(k) for k in EVAL_KEYS})
        elif "loss" in entry:
            train.append(base | {k: entry.get(k) for k in TRAIN_KEYS})
    return train, evals


def plot_curves(train: list[dict], evals: list[dict], path: Path, title: str) -> bool:
    """Draw the training curves; returns False when matplotlib is unavailable."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    if not train and not evals:
        return False
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))

    def series(rows, key):
        pts = [(r["step"], r[key]) for r in rows if r.get(key) is not None]
        return [p[0] for p in pts], [p[1] for p in pts]

    ax = axes[0][0]
    ax.plot(*series(train, "loss"), label="train loss", color="#1f77b4", linewidth=1.2)
    ax.plot(*series(evals, "eval_loss"), label="eval loss", color="#d62728", marker="o")
    ax.set_title("Loss"); ax.set_xlabel("step"); ax.legend(); ax.grid(alpha=0.3)
    ax = axes[0][1]
    ax.plot(*series(train, "learning_rate"), color="#2ca02c")
    ax.set_title("Learning rate"); ax.set_xlabel("step"); ax.grid(alpha=0.3)
    ax = axes[1][0]
    ax.plot(*series(train, "grad_norm"), color="#9467bd")
    ax.set_title("Gradient norm"); ax.set_xlabel("step"); ax.grid(alpha=0.3)
    ax = axes[1][1]
    ax.plot(*series(train, "mean_token_accuracy"), label="train", color="#1f77b4")
    ax.plot(*series(evals, "eval_mean_token_accuracy"), label="eval", color="#d62728", marker="o")
    ax.set_title("Mean token accuracy"); ax.set_xlabel("step"); ax.legend(); ax.grid(alpha=0.3)
    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return True


def build_report(run_dir: Path, train_file: Path, validation_file: Path,
                 manifest_file: Path | None, repo_root: Path, extra: dict) -> dict:
    run_config = _read_json(run_dir / "run_config.json") or {}
    metrics = _read_json(run_dir / "final_metrics.json")
    state = _last_trainer_state(run_dir) or {}
    manifest = _read_json(manifest_file) if manifest_file else None
    eval_history = [
        {"step": entry.get("step"), "eval_loss": entry["eval_loss"]}
        for entry in state.get("log_history", []) if "eval_loss" in entry
    ]
    train_log, eval_log = _histories(state)
    model_id = run_config.get("model_id")
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run_dir": str(run_dir),
        "status": "completed" if metrics is not None else "incomplete",
        "model": {
            "model_id": model_id,
            "model_family": run_config.get("model_family"),
            "requested_revision": run_config.get("model_revision"),
            "resolved_revision": _resolved_revision(model_id, run_config.get("model_revision"))
            if model_id else None,
        },
        "data": {
            "train_file": str(train_file),
            "train_sha256": _sha256(train_file),
            "train_lines": _line_count(train_file),
            "validation_file": str(validation_file),
            "validation_sha256": _sha256(validation_file),
            "validation_lines": _line_count(validation_file),
            "manifest_file": str(manifest_file) if manifest_file else None,
            "manifest_sha256": _sha256(manifest_file) if manifest_file else None,
            "manifest_summary": None if manifest is None else {
                key: manifest.get(key) for key in (
                    "dataset_version", "run_count", "problem_group_count", "sample_count",
                    "split_counts", "task_counts", "teacher_models", "rejection_counts")
            },
        },
        "training": run_config,
        "results": {
            "final_metrics": metrics,
            "best_metric": state.get("best_metric"),
            "best_model_checkpoint": state.get("best_model_checkpoint"),
            "global_step": state.get("global_step"),
            "eval_history": eval_history,
            "train_log": train_log,
            "eval_log": eval_log,
            "curves_file": None,
        },
        "environment": {
            "code_commit": _code_commit(repo_root),
            "python": platform.python_version(),
            "libraries": _library_versions(),
            "gpu": _gpu(),
            "host": platform.node(),
        },
        "extra": extra,
    }


def _fmt(value) -> str:
    return "—" if value is None else f"`{value}`"


def _num(value, style: str = "f") -> str:
    if value is None:
        return "—"
    return f"{value:.2e}" if style == "e" else f"{value:.4f}"


def render_markdown(report: dict) -> str:
    model, data, cfg = report["model"], report["data"], report["training"]
    res, env = report["results"], report["environment"]
    lora = cfg.get("lora") or {}
    profile = cfg.get("train_length_profile") or {}
    summary = data.get("manifest_summary") or {}
    lines = [
        f"# Báo cáo finetune: {model['model_id']}",
        "",
        f"- Thời điểm tạo: {report['generated_at']}",
        f"- Trạng thái: **{report['status']}**",
        f"- Thư mục run: `{report['run_dir']}`",
        "",
        "## Mô hình gốc",
        "",
        f"- Model: {_fmt(model['model_id'])} (họ {_fmt(model['model_family'])})",
        f"- Revision yêu cầu: {_fmt(model['requested_revision'])}",
        f"- Revision thực tế (HF cache): {_fmt(model['resolved_revision'])}",
        "",
        "## Dữ liệu",
        "",
        f"- Train: {_fmt(data['train_file'])}, {data['train_lines']} dòng, sha256 {_fmt(data['train_sha256'])}",
        f"- Validation: {_fmt(data['validation_file'])}, {data['validation_lines']} dòng, "
        f"sha256 {_fmt(data['validation_sha256'])}",
        f"- Manifest: {_fmt(data['manifest_file'])}, sha256 {_fmt(data['manifest_sha256'])}",
        f"- Phiên bản dataset: {_fmt(summary.get('dataset_version'))}; teacher: {_fmt(summary.get('teacher_models'))}",
        f"- Số run / nhóm đề / mẫu: {summary.get('run_count')} / {summary.get('problem_group_count')} / "
        f"{summary.get('sample_count')}",
        f"- Task được finetune: {_fmt(cfg.get('train_tasks'))}",
        f"- Mẫu thực sự dùng: train {cfg.get('train_rows')}, eval {cfg.get('eval_rows')} "
        f"(tier {_fmt(cfg.get('tiers'))}; loại do quá dài: {profile.get('dropped_overlong')})",
        f"- Token train/epoch: {cfg.get('train_tokens_per_epoch')} "
        f"(p50 {profile.get('p50')}, p95 {profile.get('p95')}, max {profile.get('max')})",
        "",
        "## Cấu hình huấn luyện",
        "",
        f"- QLoRA r={lora.get('r')}, alpha={lora.get('alpha')}, dropout={lora.get('dropout')}",
        f"- Learning rate {cfg.get('learning_rate')}, epochs {cfg.get('epochs')}, "
        f"effective batch {cfg.get('effective_batch_size')}, seed {cfg.get('seed')}",
        f"- max_length {cfg.get('max_length')}, overlong_policy {_fmt(cfg.get('overlong_policy'))}, "
        f"pad_token {_fmt(cfg.get('pad_token'))}",
        "",
        "## Kết quả",
        "",
        f"- Metric cuối: {_fmt(res['final_metrics'])}",
        f"- Best metric: {_fmt(res['best_metric'])} tại {_fmt(res['best_model_checkpoint'])}",
        f"- Số step: {res['global_step']}",
    ]
    if res["eval_history"]:
        lines += ["", "| Step | eval_loss |", "|---|---|"]
        lines += [f"| {e['step']} | {e['eval_loss']:.4f} |" for e in res["eval_history"]]
    eval_log, train_log = res.get("eval_log") or [], res.get("train_log") or []
    if eval_log:
        best = min(eval_log, key=lambda e: e["eval_loss"])
        last = eval_log[-1]
        trend = ("eval_loss vẫn giảm ở lần đo cuối: có thể còn thiếu epoch"
                 if last is best and len(eval_log) > 1 else
                 f"eval_loss thấp nhất ở step {best['step']}, sau đó không giảm thêm"
                 if last is not best else "chỉ có một lần đo eval")
        lines += ["", f"- Nhận xét đường cong: {trend}."]
    if res.get("curves_file"):
        lines += ["", "## Đường cong huấn luyện", "",
                  f"![Đường cong huấn luyện]({res['curves_file']})"]
    if eval_log:
        lines += ["", "### Eval theo step", "",
                  "| Step | Epoch | eval_loss | eval token acc | eval entropy |", "|---|---|---|---|---|"]
        lines += [f"| {e['step']} | {_num(e['epoch'])} | {_num(e['eval_loss'])} | "
                  f"{_num(e['eval_mean_token_accuracy'])} | {_num(e['eval_entropy'])} |" for e in eval_log]
    if train_log:
        lines += ["", "### Train theo step", "",
                  "| Step | Epoch | loss | lr | grad_norm | token acc |", "|---|---|---|---|---|---|"]
        lines += [f"| {t['step']} | {_num(t['epoch'])} | {_num(t['loss'])} | {_num(t['learning_rate'], 'e')} | "
                  f"{_num(t['grad_norm'])} | {_num(t['mean_token_accuracy'])} |" for t in train_log]
    lines += [
        "",
        "## Môi trường",
        "",
        f"- Commit code: {_fmt(env['code_commit'])}",
        f"- Python {env['python']}; thư viện: {_fmt(env['libraries'])}",
        f"- GPU: {_fmt(env['gpu'])}; host {_fmt(env['host'])}",
    ]
    if report["extra"]:
        lines += ["", "## Ghi chú", ""] + [f"- {k}: {v}" for k, v in report["extra"].items()]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--train-file", type=Path, required=True)
    parser.add_argument("--validation-file", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=None,
                        help="dataset_manifest.json; defaults to the one beside --train-file")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--note", action="append", default=[], metavar="KEY=VALUE",
                        help="extra facts to record, e.g. purpose=smoke or wall_seconds=275")
    args = parser.parse_args()
    manifest = args.manifest or args.train_file.parent / "dataset_manifest.json"
    extra = dict(item.split("=", 1) for item in args.note if "=" in item)
    report = build_report(args.run_dir, args.train_file, args.validation_file,
                          manifest if manifest.is_file() else None, args.repo_root, extra)
    title = f"{report['model']['model_id']} lr={report['training'].get('learning_rate')}"
    if plot_curves(report["results"]["train_log"], report["results"]["eval_log"],
                   args.run_dir / "training_curves.png", title):
        report["results"]["curves_file"] = "training_curves.png"
    (args.run_dir / "training_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.run_dir / "TRAINING_REPORT.md").write_text(render_markdown(report), encoding="utf-8")
    print(args.run_dir / "TRAINING_REPORT.md")


if __name__ == "__main__":
    main()
