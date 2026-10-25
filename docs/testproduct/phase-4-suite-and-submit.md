# Phase 4 gate — suite publication and submission

Implemented:

- immutable suite metadata pinned to a problem version and generation job;
- atomic suite publication + Current Chat readiness transition;
- publication policy checks case count, suite lock and generated-checker status;
- public suite responses exclude testcase input, expected output and artifact path;
- backend submission gate returns `SUITE_NOT_READY` before publication;
- Python 3 and C++20 submissions run asynchronously in the existing networkless
  Docker judge;
- judging revalidates suite content against the published suite hash;
- public results expose only ordinal/verdict pairs, never hidden testcase bodies;
- the View enables Submit from `submission_enabled`, sends source, and polls the
  resulting immutable-suite submission.

Gate results:

- targeted product/API tests: 19 passed;
- View typecheck/build/architecture tests: passed;
- full Python regression suite: `317 passed, 1 skipped, 41 subtests passed`.

Docker execution itself is covered through an injected deterministic judge in
the integration test. A real-Docker smoke remains environment-dependent and is
not part of the deterministic unit gate.

# Chat-first follow-up checkpoint

The product now also accepts a natural-language first turn through
`POST /v1/chats/from-message`. Ollama produces a strict `StatementDraftResponse`,
the user/assistant turns are persisted, and testcase generation begins only
after the statement artifact validates. The legacy direct-statement endpoint is
kept for API compatibility, but the View no longer exposes that form.
