# Phase 2 gate — typed background progress

Implemented:

- durable `generation_jobs` snapshots and ordered `job_events`;
- a harness-facing `ProgressEventPort`;
- machine-readable JSONL events emitted by pipeline stages;
- manager forwarding without parsing human log strings;
- SSE with `Last-Event-ID` replay;
- monotonic progress and idempotent terminal transitions;
- API restart changes interrupted work to failed, never successful;
- Current Chat state follows queued, generating and terminal generation state.

Gate result: `312 passed, 1 skipped, 41 subtests passed`.
