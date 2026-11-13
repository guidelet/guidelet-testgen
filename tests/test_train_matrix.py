def test_model_overrides_replace_shared_values():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finetune" / "scripts"))
    import train_matrix

    matrix = {
        "paths": {"train_file": "t", "validation_file": "v", "artifacts_root": "a"},
        "shared": {"max_length": 8192, "seed": 1},
        "learning_rates": [1e-4],
        "models": [{"name": "m", "model_id": "x/y", "overrides": {"max_length": 6144}}],
    }
    ((_, _, _, args),) = list(train_matrix.jobs(matrix))
    assert args[args.index("--max-length") + 1] == "6144"
    assert args.count("--max-length") == 1
