# Contributing

## Local setup

Follow the service setup in `README.md`. Keep Python dependencies inside `.venv`.
KtoxzJudge is an independent repository with its own setup and release cycle.

## Before committing

Run the Python regression suite:

```powershell
$testTemp = (New-Item -ItemType Directory -Force .test-tmp).FullName
$env:TEMP = $testTemp
$env:TMP = $testTemp
.\.venv\Scripts\python.exe -m pytest -q --basetemp .test-tmp\pytest
```

Do not commit generated outputs, SQLite databases, worktrees, model weights,
finetuning checkpoints, dependency folders or local environment files. In
particular, do not force-add `*.gguf`, `output/`, `DEMO1_/`, `.worktrees/`,
`node_modules/` or `.env.local`.

## Architecture boundaries

- `testgen/model`: product entities, policies, repository ports and use cases.
- `testgen/controller`: HTTP transport schemas and routes.
- `testgen/infrastructure`: persistence, LLM, statement and submission adapters.
- `testgen/application`: pipeline orchestration.
- `testgen/model/online_judge.py`: abstract judging service port.
- `testgen/infrastructure/online_judge.py`: shared Docker judge adapter.

External platforms use HTTP contracts. Never import another repository's source
or require a machine-local installation path to judge a submission.

Keep hidden testcase bodies inside the backend and artifacts. Public API and UI
responses may expose only testcase ordinal, verdict, timing and aggregate
metadata.

## Pull requests

Use a focused branch and keep unrelated experiment artifacts out of the diff.
Describe migrations or environment changes explicitly and include the commands
used for verification.
