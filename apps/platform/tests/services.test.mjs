import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { checkOutput } from "../services/judge/checker.mjs";
import { processNextJob } from "../services/judge/worker.mjs";
import { newId, nowIso, openDb } from "../services/shared/db.mjs";

test("token and exact checkers follow their policies", () => {
  assert.equal(checkOutput("1   2\n", "1 2\n", "token"), true);
  assert.equal(checkOutput("1   2\n", "1 2\n", "exact"), false);
  assert.equal(checkOutput("answer\r\n", "answer\n", "exact"), true);
  assert.equal(checkOutput("3", "4", "token"), false);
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
      ['IE', async () => {throw new Error('Docker unavailable');}],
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
