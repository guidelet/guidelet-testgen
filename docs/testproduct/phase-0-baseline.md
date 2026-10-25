# Phase 0 baseline

Captured: 2026-10-23 22:08 +07:00

## Final_TestcaseGenerator

- Branch: `TestProduct_v1.0`
- Starting commit: `a9f6576a9b372d8436c7cb7c4cd45707cdb29dd2`
- Python files under `testgen`: 69
- Full suite: **305 passed, 1 skipped, 41 subtests passed**
- Known warnings: four pytest collection warnings for the Pydantic class named
  `TestModelResponse`.

## KtoxzJudge source snapshot

- Source: `D:/Github/KtoxzJudge`
- Git state: unborn `main` repository (no resolvable `HEAD`).
- `npm run typecheck`: passed.
- `npm test`: production build passed; rendered home test passed.
- `npm run test:services`: 3 passed, 1 failed.

The failing service test is `auth, RBAC, per-user history and legacy admin
assignment`. It launches the real judge worker, receives `Docker unavailable`,
persists `IE`, and then expects `AC`. This is an environment-coupled baseline
test, not a regression introduced by TestProduct. During the port, auth/API
contract tests must inject a fake judge. A separate opt-in Docker smoke test will
cover the real adapter.

## Contracts to preserve

### Testcase Generator

- Existing `/v1/jobs` and `/v1/batches` clients remain compatible during the
  migration.
- Job input snapshots the complete statement.
- Certified suites keep their report, test files and suite lock/hash.
- CLI remains a supported composition entry point.

### KtoxzJudge View

- Markdown/GFM/KaTeX statement rendering.
- Python 3 and C++20 editor choices.
- Per-test result cards and submission history.
- Auth shell and responsive styling.
- Hidden tests are not returned to ordinary users.

## Refactor constraints

- No big-bang file move.
- Product Model cannot import FastAPI, React, subprocess or provider adapters.
- Controllers validate/translate only and call use cases.
- Progress will use persisted typed events, not parsed console text.
- Frontend cannot decide suite readiness independently of the backend.
