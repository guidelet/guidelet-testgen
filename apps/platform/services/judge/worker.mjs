import { getDb, newId, nowIso } from "../shared/db.mjs";
import { requestHint } from "../llm/hints.mjs";
import { JudgeInfraError, judgeWithTestgen } from "./testgen.mjs";

const workerId = process.env.JUDGE_WORKER_ID || `worker-${process.pid}`;
const pollMs = Number(process.env.JUDGE_POLL_MS || 500);
export const maxAttempts = Number(process.env.JUDGE_MAX_ATTEMPTS || 5);
const retryDelayMs = Number(process.env.JUDGE_RETRY_DELAY_MS || 5000);

function claimJob(db) {
  const now = nowIso();
  const leaseUntil = new Date(Date.now() + 30_000).toISOString();
  db.exec("BEGIN IMMEDIATE");
  try {
    const job = db.prepare(`
      SELECT * FROM judge_jobs
      WHERE status = 'QUEUED' OR (status IN ('RUNNING', 'RETRY_WAIT') AND lease_until < ?)
      ORDER BY created_at LIMIT 1
    `).get(now);
    if (!job) {
      db.exec("COMMIT");
      return null;
    }
    db.prepare(`
      UPDATE judge_jobs SET status = 'RUNNING', attempts = attempts + 1,
        lease_owner = ?, lease_until = ?, updated_at = ? WHERE id = ?
    `).run(workerId, leaseUntil, now, job.id);
    db.exec("COMMIT");
    return { ...job, attempts: job.attempts + 1 };
  } catch (error) {
    db.exec("ROLLBACK");
    throw error;
  }
}

function persistResult(db, submissionId, test, result, verdict) {
  db.prepare(`
    INSERT INTO test_results (
      id, submission_id, testcase_id, ordinal, verdict, elapsed_ms,
      memory_kb, stdout_preview, stderr_preview, points_awarded, created_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(submission_id, testcase_id) DO UPDATE SET
      verdict = excluded.verdict,
      elapsed_ms = excluded.elapsed_ms,
      memory_kb = excluded.memory_kb,
      stdout_preview = excluded.stdout_preview,
      stderr_preview = excluded.stderr_preview,
      points_awarded = excluded.points_awarded,
      created_at = excluded.created_at
  `).run(
    newId("res"),
    submissionId,
    test.id,
    test.ordinal,
    verdict,
    result.elapsedMs ?? 0,
    result.memoryKb ?? null,
    result.stdout?.slice(0, 2048) ?? null,
    result.stderr?.slice(0, 2048) ?? null,
    verdict === "AC" ? test.points : 0,
    nowIso(),
  );
}

export async function processJob(db, job, judge = judgeWithTestgen, onJudged = null) {
  const submission = db.prepare(`
    SELECT s.*, p.time_limit_ms, p.memory_limit_mb, p.checker_type
    FROM submissions s JOIN problems p ON p.id = s.problem_id WHERE s.id = ?
  `).get(job.submission_id);
  if (!submission) throw new Error(`Submission ${job.submission_id} does not exist`);
  const tests = db.prepare("SELECT * FROM testcases WHERE problem_id = ? ORDER BY ordinal").all(submission.problem_id);
  if (!tests.length) throw new Error("Problem has no testcases");
  const maxScore = tests.reduce((sum, test) => sum + test.points, 0);

  db.prepare("DELETE FROM test_results WHERE submission_id = ?").run(submission.id);
  db.prepare("UPDATE submissions SET status = 'COMPILING', started_at = ?, completed_at = NULL, compile_output = NULL, verdict = NULL, score = 0, max_score = ? WHERE id = ?")
    .run(nowIso(), maxScore, submission.id);
  // Docker setup/build/SSH can exceed the initial lease. Renew while awaiting it.
  const heartbeat = setInterval(() => {
    db.prepare("UPDATE judge_jobs SET lease_until = ?, updated_at = ? WHERE id = ? AND lease_owner = ? AND status = 'RUNNING'")
      .run(new Date(Date.now() + 30_000).toISOString(), nowIso(), job.id, workerId);
  }, 5000);
  const testsById = new Map(tests.map((test) => [test.id, test]));
  const onProgress = (event) => {
    if (event.phase === "compile" && event.verdict === "PASS") {
      db.prepare("UPDATE submissions SET status = 'RUNNING' WHERE id = ? AND status = 'COMPILING'").run(submission.id);
    } else if (event.phase === "case" && testsById.has(event.case_id)) {
      // Live per-test verdicts; final rows (with output previews) overwrite these.
      persistResult(db, submission.id, testsById.get(event.case_id), {
        elapsedMs: event.elapsed_ms, memoryKb: event.memory_kb,
      }, event.verdict);
    }
  };
  try {
    const payload = await judge(submission, tests, { idempotencyKey: `${job.id}:${job.attempts}`, onProgress });
    let overall = "AC";
    let score = 0;
    if (typeof payload.compileError === "string") {
      overall = "CE";
    } else {
      for (const [index, result] of payload.results.entries()) {
        const test = tests[index];
        if (overall === "AC" && result.verdict !== "AC") overall = result.verdict;
        if (result.verdict === "AC") score += test.points;
        persistResult(db, submission.id, test, result, result.verdict);
      }
    }
    db.prepare("UPDATE submissions SET status = ?, verdict = ?, score = ?, max_score = ?, compile_output = ?, completed_at = ? WHERE id = ?")
      .run(overall, overall, score, maxScore, payload.compileError?.slice(0, 8192) ?? null, nowIso(), submission.id);
    db.prepare("UPDATE judge_jobs SET status = 'DONE', lease_owner = NULL, lease_until = NULL, last_error = NULL, updated_at = ? WHERE id = ?")
      .run(nowIso(), job.id);
    onJudged?.(db, submission.id);
    return overall;
  } finally {
    clearInterval(heartbeat);
  }
}

export async function processNextJob(db = getDb(), judge = judgeWithTestgen, onJudged = null) {
  const job = claimJob(db);
  if (!job) return false;
  try {
    const verdict = await processJob(db, job, judge, onJudged);
    console.log(`[${workerId}] ${job.submission_id}: ${verdict}`);
  } catch (error) {
    console.error(`[${workerId}] ${job.submission_id}:`, error);
    if (error instanceof JudgeInfraError && job.attempts < maxAttempts) {
      // Infrastructure fault, not the submission's: wait, then let any worker retry.
      // Exponential backoff (5s, 15s, 45s, 135s by default) spans an API or Docker restart.
      const retryAt = new Date(Date.now() + retryDelayMs * 3 ** (job.attempts - 1)).toISOString();
      db.prepare("UPDATE submissions SET status = 'QUEUED' WHERE id = ?").run(job.submission_id);
      db.prepare(`
        UPDATE judge_jobs SET status = 'RETRY_WAIT', last_error = ?, lease_owner = NULL,
          lease_until = ?, updated_at = ? WHERE id = ?
      `).run(String(error.message || error).slice(0, 2048), retryAt, nowIso(), job.id);
      return true;
    }
    db.prepare("UPDATE submissions SET status = 'IE', verdict = 'IE', completed_at = ? WHERE id = ?")
      .run(nowIso(), job.submission_id);
    db.prepare(`
      UPDATE judge_jobs SET status = 'FAILED', last_error = ?, lease_owner = NULL,
        lease_until = NULL, updated_at = ? WHERE id = ?
    `).run(String(error.message || error).slice(0, 2048), nowIso(), job.id);
  }
  return true;
}

async function loop() {
  console.log(`Judge worker ${workerId} started (Final_TestcaseGenerator Docker runner)`);
  while (true) {
    const worked = await processNextJob(getDb(), judgeWithTestgen, requestHint);
    if (!worked) await new Promise((resolve) => setTimeout(resolve, pollMs));
  }
}

if (process.argv[1] && import.meta.filename === process.argv[1]) {
  loop().catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });
}
