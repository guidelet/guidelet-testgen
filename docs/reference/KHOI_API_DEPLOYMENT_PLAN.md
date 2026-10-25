# KHOI testcase-generation API deployment plan

## Objective

Expose the existing testcase-generation pipeline as a durable asynchronous API
on the KHOI Windows machine. Every LLM task uses Ollama
`gemma4:31b-cloud`; the API schema rejects requests that select another model.

## Verified host baseline

- Host: `KHOI@100.102.185.58` (Tailscale), Windows 11 Pro.
- CPU/RAM: i7-7820X, 8 cores / 16 threads, 16 GB RAM.
- GPU: Quadro RTX 4000, 8 GB VRAM.
- Storage: deploy to `H:\TestcaseGeneratorAPI`; H has ample free capacity.
- Ollama: `127.0.0.1:11434`, model `gemma4:31b-cloud`.
- Docker Desktop and the `testgen-judge:local` / `testgen-python2:local`
  images are installed, but Docker must be running in the interactive Windows
  session before jobs can execute.

## Request routing

- Test-model analysis, solution/validator/mutant generation, testcase and
  witness generation, repair and audit -> Ollama `gemma4:31b-cloud`.
- Compilation, execution, validation, reference consensus and coverage -> local
  Docker judge. These are deterministic pipeline stages, not LLM tasks.

## API contract

- `POST /v1/jobs`: submit one statement.
- `POST /v1/batches`: submit up to 100 statements.
- `GET /v1/jobs/{id}`: status and per-problem state.
- `GET /v1/jobs/{id}/logs`: live pipeline log.
- `GET /v1/jobs/{id}/testcases`: certified testcase payloads.
- `GET /v1/jobs/{id}/result`: full reports.
- `GET /v1/jobs/{id}/artifacts`: evidence ZIP.
- `DELETE /v1/jobs/{id}`: cancel queued/running work.
- Authentication: `X-API-Key`; bind only to the Tailscale address.

## Capacity and queue policy

- Keep `TESTGEN_API_WORKERS=1`. The host has 16 GB RAM and 8 GB VRAM, while
  Ollama, llama-server and Docker share the same machine.
- Process problems sequentially inside a job. A batch is a durable queue, not a
  request for parallel GPU inference.
- Keep Ollama completion output at 16384 tokens with a 300-second request timeout.
- Apply admission limits already enforced by Pydantic: at most 100 problems per
  batch, at most three refinement iterations and bounded candidate counts.

## Rollout

1. **Foreground canary**
   - Open Docker Desktop and wait for the Linux engine.
   - Set `TESTGEN_API_KEY` and `LLAMA_SERVER_API_KEY` in the PowerShell process.
   - Run `scripts\start_api_windows.ps1` and submit a deterministic smoke problem.
   - Verify status, logs, testcase download and artifact ZIP.
2. **Quality canary**
   - Run 5 deterministic-output problems and one audited constructive problem
     with a trusted problem-local checker.
   - Compare coverage, CodeNet TPR/TNR, duplicates, quarantine count and latency
     against the saved baseline runs.
3. **Durability**
   - Store the API secret in Windows Credential Manager or a service account secret
     store, not in source or a scheduled-task command line.
   - Run the launcher under a supervised Windows service; restart only the API,
     not active model servers.
   - Add retention for `output\api\jobs` and generated ZIP artifacts.
4. **Production exposure**
   - Keep port 8000 reachable only through Tailscale ACLs.
   - Add rate limiting, request-size enforcement at the reverse proxy and API-key
     rotation.
   - Add dependency readiness checks for Docker and Ollama before
     accepting new work.

## Known functional limit

Constructive problems with multiple valid outputs require a trusted input-aware
checker. The API intentionally does not execute an LLM-generated checker as
trusted code. For production, extend the submission schema to select a reviewed
checker template or reference an allow-listed problem-local checker.
