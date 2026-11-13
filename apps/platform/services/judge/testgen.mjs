// HTTP client for the Testcase API judge (`/v1/judge/operations`).
// The API keeps one long-lived Docker judge, persists each operation, and
// exposes per-test progress, so this worker never spawns Python itself.

export const VERDICTS = new Set(["AC", "WA", "RE", "TLE", "MLE"]);
const CHECKERS = { token: "TOKEN", exact: "EXACT", case_insensitive_token: "CASE_INSENSITIVE_TOKEN" };

/** Infrastructure failure: the submission is not at fault and may be retried. */
export class JudgeInfraError extends Error {
  constructor(message) {
    super(message);
    this.name = "JudgeInfraError";
  }
}

function settings() {
  const url = process.env.TESTGEN_API_URL || "http://127.0.0.1:8000";
  const key = process.env.TESTGEN_API_KEY;
  if (!key) throw new JudgeInfraError("TESTGEN_API_KEY is not set for the judge worker");
  return { url: url.replace(/\/+$/, ""), key };
}

export async function call(method, path, body, headers = {}) {
  const { url, key } = settings();
  let response;
  try {
    response = await fetch(`${url}${path}`, {
      method,
      headers: { "X-API-Key": key, "Content-Type": "application/json", ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(30_000),
    });
  } catch (error) {
    throw new JudgeInfraError(`Testcase API unreachable: ${error.message || error}`);
  }
  const text = await response.text();
  let payload = null;
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    // Non-JSON error bodies are reported below.
  }
  if (response.status >= 500 || response.status === 429) {
    const error = new JudgeInfraError(`Testcase API ${response.status}: ${text.slice(0, 500)}`);
    error.status = response.status;
    throw error;
  }
  if (!response.ok) {
    // 4xx means the request itself is wrong (language, limits, tests): not retryable.
    const error = new Error(`Testcase API rejected ${method} ${path} ${response.status}: ${text.slice(0, 500)}`);
    error.status = response.status;
    throw error;
  }
  return payload;
}

export function buildJudgeRequest(submission, tests) {
  const checkerType = CHECKERS[String(submission.checker_type || "token").toLowerCase()];
  if (!checkerType) throw new Error(`Unsupported checker type: ${submission.checker_type}`);
  return {
    mode: "ONLINE_JUDGE",
    language: submission.language,
    source: submission.source,
    timeLimitMs: submission.time_limit_ms,
    memoryLimitMb: submission.memory_limit_mb,
    checkerType,
    tests: tests.map((test) => ({ id: test.id, input_text: test.input_text, expected_output: test.expected_output })),
  };
}

/**
 * Judge one submission through the API.
 * `onProgress(event)` receives each new {phase, case_id, verdict, elapsed_ms, memory_kb}.
 * Returns {compileError} or {results:[{id, verdict, stdout, stderr, elapsedMs, memoryKb}]}.
 */
export async function judgeWithTestgen(submission, tests, { idempotencyKey, onProgress, pollMs = 300, deadlineMs } = {}) {
  const request = buildJudgeRequest(submission, tests);
  const created = await call("POST", "/v1/judge/operations", request, idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {});
  const deadline = Date.now() + (deadlineMs ?? 120_000 + tests.length * (submission.time_limit_ms + 5_000) * 2);
  let seen = 0;
  let record = created;
  while (true) {
    const progress = record.progress || [];
    for (; seen < progress.length; seen += 1) onProgress?.(progress[seen]);
    if (record.status === "completed") break;
    if (record.status === "failed") throw new JudgeInfraError(record.error || "judge operation failed");
    if (record.status === "canceled") throw new JudgeInfraError("judge operation was canceled");
    if (Date.now() > deadline) {
      await call("DELETE", `/v1/judge/operations/${record.operation_id}`).catch(() => {});
      throw new JudgeInfraError("judge operation exceeded its deadline");
    }
    await new Promise((resolve) => setTimeout(resolve, pollMs));
    record = await call("GET", `/v1/judge/operations/${created.operation_id}`);
  }
  const payload = record.result || {};
  if (typeof payload.compileError === "string") return { compileError: payload.compileError, results: [] };
  const results = payload.results;
  if (
    !Array.isArray(results) ||
    results.length !== tests.length ||
    results.some((row, index) => row.id !== tests[index].id || !VERDICTS.has(row.verdict))
  ) {
    throw new JudgeInfraError("Incomplete or invalid judge results");
  }
  return payload;
}
