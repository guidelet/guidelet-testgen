import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { DatabaseSync } from "node:sqlite";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import test from "node:test";

async function freePort() {
  return new Promise((resolve, reject) => {
    const server = http.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      server.close(() => resolve(address.port));
    });
  });
}

async function waitForHealth(base, child) {
  for (let index = 0; index < 80; index += 1) {
    if (child.exitCode !== null) throw new Error(`Platform exited with ${child.exitCode}`);
    try {
      const response = await fetch(`${base}/healthz`);
      if (response.ok) return;
    } catch (error) {
      void error;
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  throw new Error("Platform did not become healthy");
}

function legacyDatabase(filename) {
  const db = new DatabaseSync(filename);
  db.exec(`
    PRAGMA foreign_keys = ON;
    CREATE TABLE problems (
      id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, title TEXT NOT NULL, statement TEXT NOT NULL,
      time_limit_ms INTEGER NOT NULL DEFAULT 1000, memory_limit_mb INTEGER NOT NULL DEFAULT 256,
      checker_type TEXT NOT NULL DEFAULT 'token', allowed_languages TEXT NOT NULL DEFAULT '["python3","cpp20"]',
      status TEXT NOT NULL DEFAULT 'published', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE submissions (
      id TEXT PRIMARY KEY, problem_id TEXT NOT NULL REFERENCES problems(id), language TEXT NOT NULL,
      source TEXT NOT NULL, status TEXT NOT NULL, verdict TEXT, compile_output TEXT, score INTEGER NOT NULL DEFAULT 0,
      max_score INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, started_at TEXT, completed_at TEXT
    );
  `);
  const now = new Date().toISOString();
  db.prepare(`INSERT INTO problems (id, slug, title, statement, created_at, updated_at) VALUES ('legacy_problem', 'legacy', 'Legacy', '# Legacy', ?, ?)`).run(now, now);
  db.prepare(`INSERT INTO submissions (id, problem_id, language, source, status, verdict, created_at) VALUES ('legacy_submission', 'legacy_problem', 'python3', 'print(1)', 'AC', 'AC', ?)`).run(now);
  db.close();
}

test("auth, RBAC, per-user history and legacy admin assignment", async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "ktoxzjudge-auth-test-"));
  const databasePath = path.join(root, "auth.db");
  legacyDatabase(databasePath);
  const port = await freePort();
  const base = `http://127.0.0.1:${port}`;
  const env = {
    ...process.env,
    KTOXZJUDGE_DB_PATH: databasePath,
    KTOXZJUDGE_ADMIN_PASSWORD: "test-admin-123",
    PLATFORM_PORT: String(port),
    JUDGE_POLL_MS: "25",
  };
  const platform = spawn(process.execPath, ["services/platform/server.mjs"], { cwd: process.cwd(), env, stdio: "ignore", windowsHide: true });

  async function request(pathname, { cookie, ...init } = {}) {
    const headers = new Headers(init.headers);
    if (init.body && !headers.has("content-type")) headers.set("content-type", "application/json");
    if (cookie) headers.set("cookie", cookie);
    if (!["GET", "HEAD"].includes(init.method || "GET")) headers.set("origin", "http://localhost:3000");
    const response = await fetch(`${base}${pathname}`, { ...init, headers });
    const body = await response.json();
    return { response, body, cookie: response.headers.get("set-cookie")?.split(";", 1)[0] };
  }

  try {
    await waitForHealth(base, platform);
    const anonymous = await request("/api/v1/submissions");
    assert.equal(anonymous.response.status, 401);

    const adminLogin = await request("/api/v1/auth/login", { method: "POST", body: JSON.stringify({ username: "admin", password: "test-admin-123" }) });
    assert.equal(adminLogin.response.status, 200);
    assert.equal(adminLogin.body.user.role, "ADMIN");
    const adminCookie = adminLogin.cookie;

    const legacyHistory = await request("/api/v1/submissions", { cookie: adminCookie });
    assert.equal(legacyHistory.body.submissions.some((item) => item.id === "legacy_submission" && item.username === "admin"), true);

    const createdUser = await request("/api/v1/users", { cookie: adminCookie, method: "POST", body: JSON.stringify({ username: "alice", password: "alice-pass-123", role: "USER" }) });
    assert.equal(createdUser.response.status, 201);
    const aliceLogin = await request("/api/v1/auth/login", { method: "POST", body: JSON.stringify({ username: "alice", password: "alice-pass-123" }) });
    const aliceCookie = aliceLogin.cookie;

    const aliceHistory = await request("/api/v1/submissions", { cookie: aliceCookie });
    assert.deepEqual(aliceHistory.body.submissions, []);
    const forbidden = await request("/api/v1/problems", { cookie: aliceCookie, method: "POST", body: JSON.stringify({ title: "No", statement: "No" }) });
    assert.equal(forbidden.response.status, 403);

    const problems = await request("/api/v1/problems");
    const problem = problems.body.problems.find((item) => item.testCount > 0);
    const testcaseList = await request(`/api/v1/problems/${problem.id}/testcases`, { cookie: adminCookie });
    const editableTest = testcaseList.body.testcases[0];
    // Imported stress cases exceed the former 256 KiB request limit.
    const largeInput = "123456789 987654321\n".repeat(80_000);
    const largeOutput = "1000000000\n".repeat(30_000);
    const largeUpdate = await request(`/api/v1/testcases/${editableTest.id}`, {
      cookie: adminCookie, method: "PATCH",
      body: JSON.stringify({ input: largeInput, expectedOutput: largeOutput }),
    });
    assert.equal(largeUpdate.response.status, 200);
    assert.equal(largeUpdate.body.testcase.input, largeInput);
    assert.equal(largeUpdate.body.testcase.expectedOutput, largeOutput);
    const largeCreate = await request("/api/v1/problems/legacy_problem/testcases", {
      cookie: adminCookie, method: "POST",
      body: JSON.stringify({ ordinal: 1, input: largeInput, expectedOutput: largeOutput }),
    });
    assert.equal(largeCreate.response.status, 201);
    assert.equal(largeCreate.body.testcase.input, largeInput);
    const oversizedLogin = await request("/api/v1/auth/login", {
      method: "POST", body: JSON.stringify({username:"admin", password:"x".repeat(17 * 1024)}),
    });
    assert.equal(oversizedLogin.response.status, 413);
    assert.match(oversizedLogin.body.error.message, /16 KB/);
    const testcaseUpdate = await request(`/api/v1/testcases/${editableTest.id}`, {
      cookie: adminCookie,
      method: "PATCH",
      body: JSON.stringify({ ordinal: editableTest.ordinal, input: "2 3\n", expectedOutput: "5\n", visibility: "sample", points: 25 }),
    });
    assert.equal(testcaseUpdate.response.status, 200);
    assert.equal(testcaseUpdate.body.testcase.input, "2 3\n");
    assert.equal(testcaseUpdate.body.testcase.expectedOutput, "5\n");
    assert.equal(testcaseUpdate.body.testcase.visibility, "sample");
    assert.equal(testcaseUpdate.body.testcase.points, 25);
    const submissionResponse = await request("/api/v1/submissions", { cookie: aliceCookie, method: "POST", body: JSON.stringify({ problemId: problem.id, language: "python3", source: "a,b=map(int,input().split())\nprint(a+b)\n" }) });
    assert.equal(submissionResponse.response.status, 202);
    const submissionId = submissionResponse.body.submission.id;
    const resultDb = new DatabaseSync(databasePath);
    const judgedTest = resultDb.prepare("SELECT id, ordinal, points FROM testcases WHERE problem_id = ? ORDER BY ordinal LIMIT 1").get(problem.id);
    const judgedAt = new Date().toISOString();
    resultDb.prepare("UPDATE submissions SET status = 'AC', verdict = 'AC', score = ?, max_score = ?, started_at = ?, completed_at = ? WHERE id = ?")
      .run(judgedTest.points, judgedTest.points, judgedAt, judgedAt, submissionId);
    resultDb.prepare("INSERT INTO test_results (id, submission_id, testcase_id, ordinal, verdict, elapsed_ms, points_awarded, created_at) VALUES (?, ?, ?, ?, 'AC', 1, ?, ?)")
      .run(`res_${Date.now()}`, submissionId, judgedTest.id, judgedTest.ordinal, judgedTest.points, judgedAt);
    resultDb.prepare("UPDATE judge_jobs SET status = 'DONE', updated_at = ? WHERE submission_id = ?").run(judgedAt, submissionId);
    resultDb.close();
    const submission = (await request(`/api/v1/submissions/${submissionId}`, { cookie: aliceCookie })).body.submission;
    assert.equal(submission.verdict, "AC");
    const ownHistory = await request("/api/v1/submissions", { cookie: aliceCookie });
    assert.equal(ownHistory.body.submissions.length, 1);
    assert.equal(ownHistory.body.submissions[0].username, "alice");
    assert.equal("source" in ownHistory.body.submissions[0], false);
    const submissionDetail = await request(`/api/v1/submissions/${submission.id}`, { cookie: aliceCookie });
    assert.equal(submissionDetail.body.submission.source, "a,b=map(int,input().split())\nprint(a+b)\n");
    assert.equal(submissionDetail.body.submission.problemTitle, problem.title);
    assert.equal(submissionDetail.body.submission.tests.length > 0, true);

    const changed = await request("/api/v1/auth/password", { cookie: aliceCookie, method: "PATCH", body: JSON.stringify({ currentPassword: "alice-pass-123", newPassword: "alice-new-pass-123" }) });
    assert.equal(changed.response.status, 200);
    assert.equal(changed.body.user.mustChangePassword, false);
  } finally {
    platform.kill("SIGTERM");
    await new Promise((resolve) => setTimeout(resolve, 100));
    const resolved = path.resolve(root);
    if (resolved.startsWith(path.resolve(os.tmpdir()) + path.sep) && path.basename(resolved).startsWith("ktoxzjudge-auth-test-")) {
      fs.rmSync(resolved, { recursive: true, force: true });
    }
  }
});
