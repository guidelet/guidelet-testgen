"""Compare the learning-rate runs of one model family in a fine-tune matrix.

Reads ``training_report.json`` of every ``<artifacts_root>/<family>/lr*`` run
(written by ``write_training_report.py``) and writes ``FAMILY_REPORT.md`` plus,
when matplotlib is installed, ``family_curves.png`` with the train and eval loss
of every learning rate overlaid. The pick shown is the lowest final eval_loss,
the same rule ``train_matrix.py select`` uses; this script only reports it.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def load_runs(family_dir: Path) -> list[dict]:
    runs = []
    for run_dir in sorted(family_dir.glob("lr*")):
        path = run_dir / "training_report.json"
        if not path.is_file():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        metrics = report["results"].get("final_metrics") or {}
        runs.append({
            "name": run_dir.name,
            "learning_rate": report["training"].get("learning_rate"),
            "status": report["status"],
            "final_eval_loss": metrics.get("eval_loss"),
            "final_eval_token_accuracy": metrics.get("eval_mean_token_accuracy"),
            "global_step": report["results"].get("global_step"),
            "train_log": report["results"].get("train_log") or [],
            "eval_log": report["results"].get("eval_log") or [],
            "report": f"{run_dir.name}/TRAINING_REPORT.md",
        })
    runs.sort(key=lambda r: r["learning_rate"] or 0)
    return runs


def pick(runs: list[dict]) -> dict | None:
    done = [r for r in runs if r["final_eval_loss"] is not None]
    return min(done, key=lambda r: r["final_eval_loss"]) if done else None


def plot(runs: list[dict], path: Path, title: str) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    for run in runs:
        label = f"lr={run['learning_rate']}"
        train = [(t["step"], t["loss"]) for t in run["train_log"] if t.get("loss") is not None]
        evals = [(e["step"], e["eval_loss"]) for e in run["eval_log"] if e.get("eval_loss") is not None]
        if train:
            axes[0].plot(*zip(*train), label=label, linewidth=1.2)
        if evals:
            axes[1].plot(*zip(*evals), label=label, marker="o")
    for ax, name in zip(axes, ("Train loss", "Eval loss")):
        ax.set_title(name); ax.set_xlabel("step"); ax.grid(alpha=0.3); ax.legend()
    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return True


def _num(value) -> str:
    return "—" if value is None else f"{value:.4f}"


def render(family: str, runs: list[dict], best: dict | None, curves: str | None) -> str:
    lines = [f"# Báo cáo họ model: {family}", "",
             f"- Thời điểm tạo: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
             f"- Số run có báo cáo: {len(runs)}", "",
             "## So sánh learning rate", "",
             "| Run | LR | Trạng thái | Step | eval_loss cuối | eval token acc | eval_loss thấp nhất (step) | Báo cáo |",
             "|---|---|---|---|---|---|---|---|"]
    for r in runs:
        low = min(r["eval_log"], key=lambda e: e["eval_loss"]) if r["eval_log"] else None
        low_text = f"{low['eval_loss']:.4f} ({low['step']})" if low else "—"
        lines.append(f"| {r['name']} | {r['learning_rate']} | {r['status']} | {r['global_step']} | "
                     f"{_num(r['final_eval_loss'])} | {_num(r['final_eval_token_accuracy'])} | "
                     f"{low_text} | [{r['report']}]({r['report']}) |")
    lines += ["", "## Lựa chọn", ""]
    if best:
        lines.append(f"- LR được chọn (eval_loss cuối thấp nhất): **{best['learning_rate']}** "
                     f"(eval_loss {best['final_eval_loss']:.4f}).")
    else:
        lines.append("- Chưa có run nào hoàn tất.")
    lines.append("- eval_loss chỉ đo mức model tái tạo câu trả lời của teacher trên tập validation; "
                 "chất lượng sinh test thật được đo ở bước đánh giá CH2.")
    if curves:
        lines += ["", "## Đường cong", "", f"![Đường cong các LR]({curves})"]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--family-dir", type=Path, required=True,
                        help="e.g. finetune/artifacts/sft-v2/qwen2.5-coder-7b")
    args = parser.parse_args()
    runs = load_runs(args.family_dir)
    best = pick(runs)
    curves = "family_curves.png" if plot(runs, args.family_dir / "family_curves.png",
                                         args.family_dir.name) else None
    (args.family_dir / "FAMILY_REPORT.md").write_text(
        render(args.family_dir.name, runs, best, curves), encoding="utf-8")
    summary = {k: v for k, v in (best or {}).items() if k not in ("train_log", "eval_log")}
    (args.family_dir / "family_report.json").write_text(json.dumps(
        {"family": args.family_dir.name, "best": summary,
         "runs": [{k: v for k, v in r.items() if k not in ("train_log", "eval_log")} for r in runs]},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.family_dir / "FAMILY_REPORT.md")


if __name__ == "__main__":
    main()
