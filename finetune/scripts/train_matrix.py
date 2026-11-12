"""Run (or print) every training job of a fine-tune matrix, then pick winners.

    python finetune/scripts/train_matrix.py run finetune/configs/sft-v2-matrix.json --dry-run
    python finetune/scripts/train_matrix.py run finetune/configs/sft-v2-matrix.json --only qwen2.5-coder-7b
    python finetune/scripts/train_matrix.py select finetune/configs/sft-v2-matrix.json

A job whose ``final_metrics.json`` exists is skipped, so the matrix can be
resumed.  ``select`` picks, per model, the learning rate with the lowest final
validation loss and writes ``selection.json``; only that adapter is exported.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRAIN = Path(__file__).resolve().parent / "train_qlora.py"


def jobs(matrix: dict):
    paths, shared = matrix["paths"], matrix["shared"]
    for model in matrix["models"]:
        for lr in matrix["learning_rates"]:
            out = ROOT / paths["artifacts_root"] / model["name"] / f"lr{lr:g}"
            args = [sys.executable, str(TRAIN),
                    "--train-file", str(ROOT / paths["train_file"]),
                    "--validation-file", str(ROOT / paths["validation_file"]),
                    "--output-dir", str(out), "--model-id", model["model_id"],
                    "--learning-rate", str(lr)]
            # Per-model overrides (e.g. a shorter max_length for a large-vocabulary model).
            for key, value in {**shared, **model.get("overrides", {})}.items():
                args += [f"--{key.replace('_', '-')}", str(value)]
            yield model["name"], lr, out, args


def command_run(matrix: dict, args) -> int:
    failures = 0
    for name, lr, out, command in jobs(matrix):
        if args.only and name not in args.only:
            continue
        if (out / "final_metrics.json").is_file():
            print(f"skip {name} lr={lr:g}: finished")
            continue
        print(f"train {name} lr={lr:g}", flush=True)
        if args.dry_run:
            print("  " + " ".join(command))
            continue
        out.mkdir(parents=True, exist_ok=True)
        with (out / "train.log").open("a", encoding="utf-8") as log:
            result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            failures += 1
            print(f"  failed (exit {result.returncode}); see {out / 'train.log'}", file=sys.stderr)
    return 1 if failures else 0


def command_select(matrix: dict, path: Path) -> int:
    selection = {}
    for name, lr, out, _ in jobs(matrix):
        metrics_path = out / "final_metrics.json"
        if not metrics_path.is_file():
            continue
        loss = json.loads(metrics_path.read_text(encoding="utf-8")).get("eval_loss")
        best = selection.get(name)
        if loss is not None and (best is None or loss < best["eval_loss"]):
            selection[name] = {"learning_rate": lr, "eval_loss": loss,
                               "adapter": str((out / "final_adapter").relative_to(ROOT))}
    missing = [m["name"] for m in matrix["models"] if m["name"] not in selection]
    target = ROOT / matrix["paths"]["artifacts_root"] / "selection.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"matrix": str(path), "selected": selection,
                                  "missing": missing}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(selection, indent=2))
    if missing:
        print(f"no finished run for: {', '.join(missing)}", file=sys.stderr)
    return 1 if missing else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("matrix", type=Path)
    run.add_argument("--only", nargs="+")
    run.add_argument("--dry-run", action="store_true")
    select = sub.add_parser("select")
    select.add_argument("matrix", type=Path)
    args = parser.parse_args(argv)
    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    return command_run(matrix, args) if args.command == "run" else command_select(matrix, args.matrix)


if __name__ == "__main__":
    raise SystemExit(main())
