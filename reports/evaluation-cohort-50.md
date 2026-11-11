# Frozen 50-problem model-comparison cohort

The machine-readable selection and the reason for **each** problem are in
[`config/evaluation_holdout_50.json`](../config/evaluation_holdout_50.json).
The fixed seed is `ktoxz-evaluation-2026-10-29-v1`. The manifest contains 15
easy, 20 medium, and 15 hard problems. These are curated complexity strata,
not official contest ratings. The SHA-256 of the sorted 50 IDs is
`8d2f703457cbea05540223d0def02c622ec2028f09b722ad3793cc520845bbd3`.

The cohort includes 16 non-default checker cases: 12 `EXACT`, two `FLOAT`,
and two `PYTHON_SCRIPT`. Every selected statement was checked for interactive
markers; no interactive problem is included. The selection spans arithmetic,
strings, graph and tree problems, geometry, simulation, and puzzles. This
combination exposes different input grammars, output formats, resource demands,
and checker behavior without choosing only simple token-output tasks.

Forty-eight selected IDs occur in the original CodeNet staging metadata on
`ktoxz`; their titles were cross-checked against the workspace statements.
The other two are Codeforces floating-point cases. The `ktoxz` pilot SQLite database at
`/home/khoi/codenet-pilot/data/full.sqlite3` currently contains 2,000 labeled
submissions for ten CodeNet IDs (`p00001`–`p00010`). The larger CodeNet staging
source at `/srv/guidelet/staging/codenet` has 4,053 problem metadata rows and
submission parquet shards. The pilot DB cannot by itself supply oracle labels
for this 50-problem cohort. A filtered scan of the full staging submissions
verified that all 48 matched CodeNet IDs have both `Accepted` and `Wrong Answer`
rows. The two Codeforces floating-point cases do not have CodeNet oracle labels;
use them for generator and checker comparison, and calculate oracle TPR/TNR
on the 48 labeled CodeNet cases. In particular, the workspace statements labeled
`p00004` and `p00005` do not match the names of those IDs in the original
CodeNet metadata. Both IDs are excluded from this cohort. Oracle evaluation
must compare the exact statement and dataset ID before using a submission.

The fine-tuning collector skips selected problem IDs and matching statement
hashes. The Kaggle dataset packager rejects a package that contains any
selected problem ID. The holdout can be used for model comparison only; it
must not enter training, validation, or in-training test splits.

Batch runs should use `--min-total-cases 18` (the current pipeline default).
Each batch result now records `below_case_floor` and marks an undersized suite
failed. Changing this floor after results are generated requires rerunning
the batch for a comparable experiment.
