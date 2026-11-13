import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import http from "node:http";
import { buildJudgeRequest, judgeWithTestgen, JudgeInfraError } from "../services/judge/testgen.mjs";
import { processNextJob } from "../services/judge/worker.mjs";
import { newId, nowIso, openDb } from "../services/shared/db.mjs";

test("judge request maps platform checker names to the API contract", () => {
  const request = buildJudgeRequest(
    { language: "python3", source: "print(1)", time_limit_ms: 1000, memory_limit_mb: 256, checker_type: "exact" },
    [{ id: "t1", input_text: "", expected_output: "1\n", points: 1 }],
  );
  assert.equal(request.checkerType, "EXACT");
  assert.deepEqual(request.tests, [{ id: "t1", input_text: "", expected_output: "1\n" }]);
});

test("judge worker persists per-test results from the Docker adapter", async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "ktoxzjudge-test-"));
  const db = openDb({ path: path.join(root, "judge.db") });
  try {
    const problem = db.prepare("SELECT id FROM problems WHERE slug = ?").get("tong-hai-so");
    const submissionId = newId("sub");
    const jobId = newId("job");
    const now = nowIso();
    const source = `#include <iostream>
int main(){ long long a,b; std::cin>>a>>b; std::cout<<(a+b)<<"\\n"; }
`;
    db.prepare(`
      INSERT INTO submissions (id, problem_id, language, source, status, created_at)
      VALUES (?, ?, 'cpp20', ?, 'QUEUED', ?)
    `).run(submissionId, problem.id, source, now);
    db.prepare(`
      INSERT INTO judge_jobs (id, submission_id, status, created_at, updated_at)
      VALUES (?, ?, 'QUEUED', ?, ?)
    `).run(jobId, submissionId, now, now);

    let calls = 0;
    const judge = async (submission, tests) => {
      calls++;
      assert.equal(submission.language, 'cpp20');
      assert.equal(tests.length, 3);
      return {results: tests.map(t => ({id:t.id, verdict:'AC', elapsedMs:1, stdout:t.expected_output, stderr:''}))};
    };
    assert.equal(await processNextJob(db, judge), true);
    assert.equal(calls, 1);
    const submission = db.prepare("SELECT status, verdict FROM submissions WHERE id = ?").get(submissionId);
    const results = db.prepare("SELECT verdict FROM test_results WHERE submission_id = ? ORDER BY ordinal").all(submissionId);
    assert.equal(submission.status, "AC");
    assert.equal(submission.verdict, "AC");
    assert.deepEqual(results.map((row) => row.verdict), ["AC", "AC", "AC"]);
    for (const [expected, adapter] of [
      ['CE', async () => ({compileError:'syntax error',results:[]})],
      ['WA', async (_submission, tests) => ({results:tests.map((t,i)=>({id:t.id,verdict:i===0?'WA':'AC',elapsedMs:1,stdout:'0',stderr:''}))})],
      ['IE', async () => {throw new Error('bad request');}],
    ]) {
      db.prepare("UPDATE judge_jobs SET status = 'QUEUED' WHERE id = ?").run(jobId);
      assert.equal(await processNextJob(db, adapter), true);
      const row=db.prepare('SELECT verdict,score FROM submissions WHERE id = ?').get(submissionId);
      assert.equal(row.verdict, expected);
      assert.equal(row.score,expected==='WA'?2:0);
      if(expected==='IE') {
        assert.equal(db.prepare('SELECT status FROM judge_jobs WHERE id = ?').get(jobId).status,'FAILED');
        assert.equal(db.prepare('SELECT count(*) n FROM test_results WHERE submission_id = ?').get(submissionId).n,0);
      }
    }
  } finally {
    db.close();
    const resolved = path.resolve(root);
    if (resolved.startsWith(path.resolve(os.tmpdir()) + path.sep) && path.basename(resolved).startsWith("ktoxzjudge-test-")) {
      fs.rmSync(resolved, { recursive: true, force: true });
    }
  }
});

function seededSubmission(db) {
  const problem = db.prepare("SELECT id FROM problems WHERE slug = ?").get("tong-hai-so");
  const submissionId = newId("sub");
  const jobId = newId("job");
  const now = nowIso();
  db.prepare("INSERT INTO submissions (id, problem_id, language, source, status, created_at) VALUES (?, ?, 'python3', 'x', 'QUEUED', ?)")
    .run(submissionId, problem.id, now);
  db.prepare("INSERT INTO judge_jobs (id, submission_id, status, created_at, updated_at) VALUES (?, ?, 'QUEUED', ?, ?)")
    .run(jobId, submissionId, now, now);
  return { submissionId, jobId };
}

function tempDb() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "ktoxzjudge-test-"));
  return { root, db: openDb({ path: path.join(root, "judge.db") }) };
}

test("infrastructure failures are retried, then marked IE", async () => {
  const { root, db } = tempDb();
  try {
    const { submissionId, jobId } = seededSubmission(db);
    const failing = async () => { throw new JudgeInfraError("Testcase API 503"); };
    assert.equal(await processNextJob(db, failing), true);
    let job = db.prepare("SELECT status, attempts FROM judge_jobs WHERE id = ?").get(jobId);
    assert.equal(job.status, "RETRY_WAIT");
    assert.equal(db.prepare("SELECT status FROM submissions WHERE id = ?").get(submissionId).status, "QUEUED");
    for (let i = 0; i < 8; i += 1) {
      db.prepare("UPDATE judge_jobs SET lease_until = ? WHERE id = ? AND status = 'RETRY_WAIT'").run("2000-01-01T00:00:00.000Z", jobId);
      await processNextJob(db, failing);
    }
    job = db.prepare("SELECT status, attempts FROM judge_jobs WHERE id = ?").get(jobId);
    assert.equal(job.status, "FAILED");
    assert.equal(job.attempts, 5);
    assert.equal(db.prepare("SELECT verdict FROM submissions WHERE id = ?").get(submissionId).verdict, "IE");
  } finally {
    db.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("live progress writes per-test verdicts before the final result", async () => {
  const { root, db } = tempDb();
  try {
    const { submissionId } = seededSubmission(db);
    let midway;
    const judge = async (_submission, tests, { onProgress }) => {
      onProgress({ phase: "compile", verdict: "PASS" });
      onProgress({ phase: "case", case_id: tests[0].id, verdict: "MLE", elapsed_ms: 3, memory_kb: 300000 });
      midway = {
        status: db.prepare("SELECT status FROM submissions WHERE id = ?").get(submissionId).status,
        rows: db.prepare("SELECT verdict, memory_kb FROM test_results WHERE submission_id = ?").all(submissionId),
      };
      return { results: tests.map((t, i) => ({ id: t.id, verdict: i === 0 ? "MLE" : "AC", elapsedMs: 1, memoryKb: 10, stdout: "", stderr: "" })) };
    };
    await processNextJob(db, judge);
    assert.equal(midway.status, "RUNNING");
    assert.deepEqual(midway.rows.map((r) => ({ ...r })), [{ verdict: "MLE", memory_kb: 300000 }]);
    assert.equal(db.prepare("SELECT verdict FROM submissions WHERE id = ?").get(submissionId).verdict, "MLE");
  } finally {
    db.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("HTTP client polls the operation and forwards progress", async () => {
  let gets = 0;
  const server = http.createServer((req, res) => {
    assert.equal(req.headers["x-api-key"], "k");
    res.setHeader("Content-Type", "application/json");
    if (req.method === "POST") {
      assert.equal(req.headers["idempotency-key"], "job:1");
      res.statusCode = 202;
      return res.end(JSON.stringify({ operation_id: "op1", status: "queued", progress: [] }));
    }
    gets += 1;
    const progress = [{ phase: "compile", verdict: "PASS" }, { phase: "case", case_id: "t1", verdict: "AC" }];
    if (gets === 1) return res.end(JSON.stringify({ operation_id: "op1", status: "running", progress: progress.slice(0, 1) }));
    res.end(JSON.stringify({ operation_id: "op1", status: "completed", progress, result: { results: [{ id: "t1", verdict: "AC", stdout: "1" }] } }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  process.env.TESTGEN_API_URL = `http://127.0.0.1:${server.address().port}`;
  process.env.TESTGEN_API_KEY = "k";
  try {
    const events = [];
    const payload = await judgeWithTestgen(
      { language: "python3", source: "print(1)", time_limit_ms: 1000, memory_limit_mb: 256, checker_type: "token" },
      [{ id: "t1", input_text: "", expected_output: "1" }],
      { idempotencyKey: "job:1", onProgress: (event) => events.push(event.phase), pollMs: 5 },
    );
    assert.equal(payload.results[0].verdict, "AC");
    assert.deepEqual(events, ["compile", "case"]);
  } finally {
    server.close();
  }
});

test("chat suites import once per suite hash and respect chat ownership", async () => {
  const { problemForChat } = await import("../services/platform/chat-problems.mjs");
  const { root, db } = tempDb();
  const sha = "a".repeat(64);
  const seen = [];
  const server = http.createServer((req, res) => {
    seen.push({ url: req.url, owner: req.headers["x-product-user-id"] });
    res.setHeader("Content-Type", "application/json");
    if (req.url === "/v1/chats/chat_other") { res.statusCode = 404; return res.end("{}"); }
    if (req.url === "/v1/chats/chat_1") return res.end(JSON.stringify({ id: "chat_1" }));
    res.end(JSON.stringify({
      chat_id: "chat_1", title: "Tổng", statement: "# Tổng", suite_id: "s1", suite_sha256: sha,
      time_limit_ms: 1500, memory_limit_mb: 128, checker_type: "TOKEN",
      cases: [{ ordinal: 1, input: "1 2\n", expected: "3\n" }, { ordinal: 2, input: "2 2\n", expected: "4\n" }],
    }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  process.env.TESTGEN_API_URL = `http://127.0.0.1:${server.address().port}`;
  process.env.TESTGEN_API_KEY = "k";
  try {
    const user = { id: "usr_1", role: "USER" };
    const first = await problemForChat(db, "chat_1", user);
    const second = await problemForChat(db, "chat_1", user);
    assert.equal(first.id, second.id);
    assert.equal(first.status, "chat");
    assert.equal(first.time_limit_ms, 1500);
    assert.equal(db.prepare("SELECT COUNT(*) n FROM testcases WHERE problem_id = ?").get(first.id).n, 2);
    assert.equal(seen[0].owner, "usr_1");
    await assert.rejects(problemForChat(db, "chat_other", user), (error) => error.status === 404);
  } finally {
    server.close();
    db.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("hints: queued after a wrong verdict, leak-guarded, logged, and exposed only when clean", async () => {
  const hints = await import("../services/llm/hints.mjs");
  const { root, db } = tempDb();
  try {
    const { submissionId } = seededSubmission(db);
    const judge = async (_s, tests) => ({ results: tests.map((t, i) => ({ id: t.id, verdict: i ? "AC" : "WA", elapsedMs: 1, stdout: "", stderr: "" })) });
    await processNextJob(db, judge, hints.requestHint);
    assert.equal(db.prepare("SELECT status FROM hint_interactions WHERE submission_id = ?").get(submissionId).status, "PENDING");

    const prompts = [];
    let calls = 0;
    const leaky = async (messages) => {
      prompts.push(JSON.stringify(messages));
      calls += 1;
      return calls === 1 ? "Sửa thành:\n```python\nprint(a+b)\n```" : "Hãy xem lại trường hợp hai số âm.";
    };
    assert.equal(await hints.processNextHint(db, leaky), true);
    const row = db.prepare("SELECT * FROM hint_interactions WHERE submission_id = ?").get(submissionId);
    assert.equal(row.status, "DONE");
    assert.equal(row.policy, "rule-v1");
    assert.ok([1, 2, 3].includes(row.level));
    assert.equal(JSON.parse(row.learner_state).verdict, "WA");
    assert.match(row.prompt_sha256, /^[a-f0-9]{64}$/u);
    assert.deepEqual(hints.publicHint(db, submissionId), { status: "DONE", level: row.level, text: "Hãy xem lại trường hợp hai số âm." });
    // Only verdicts per test reach the model, never hidden inputs/outputs.
    assert.match(prompts[0], /Kết quả từng test \(chỉ verdict\): #1: WA, #2: AC, #3: AC/u);
    assert.ok(!prompts[0].includes("input_text") && !prompts[0].includes("expected_output"));

    hints.requestHint(db, submissionId);
    await hints.processNextHint(db, async () => "```cpp\nint main(){}\n```");
    assert.equal(hints.publicHint(db, submissionId).status, "BLOCKED");
    assert.equal(hints.publicHint(db, submissionId).text, null);
    assert.equal(hints.leakReason("Kiểm tra điều kiện dừng của vòng lặp."), null);
  } finally {
    db.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("hint guard: approach names below level 3, inline expressions, learner quotes allowed", async () => {
  const { leakReason } = await import("../services/llm/hints.mjs");
  assert.match(leakReason("Hãy nghiên cứu Quy hoạch động.", 1), /approach/u);
  assert.equal(leakReason("Hãy nghiên cứu Quy hoạch động.", 3), null);
  assert.match(leakReason("Thử dùng `a+b` xem.", 2, "print(a-b)"), /inline code/u);
  assert.equal(leakReason("Bạn đang dùng `a-b`, đúng với đề chưa?", 2, "print(a-b)"), null);
  assert.equal(leakReason("Biến `data` chứa gì sau `split()`?", 2), null);
  assert.equal(leakReason("Kiểm tra trường hợp n = 1.", 1), null);
});
