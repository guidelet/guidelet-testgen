import http from "node:http";
import { unzipSync } from "fflate";
import { getDb, mapProblem, newId, nowIso } from "../shared/db.mjs";
import { maxSourceBytes, platformPort } from "../shared/config.mjs";
import { handleHttpError, HttpError, readBuffer, readJson, sendJson } from "../shared/http.mjs";
import { hashPassword, verifyPassword } from "../shared/passwords.mjs";
import { ensureHintTable, publicHint } from "../llm/hints.mjs";
import { problemForChat } from "./chat-problems.mjs";
import { createSession, destroySession, getCurrentUser, publicUser, requireAdmin, requireUser } from "./auth.mjs";

const db = getDb();
const TESTCASE_JSON_LIMIT = 16 * 1024 * 1024;
const ZIP_LIMIT = 10 * 1024 * 1024;
const UNZIPPED_LIMIT = 50 * 1024 * 1024;
const MAX_TESTS_PER_ZIP = 200;

function requireString(value, field, max = 100_000) {
  if (typeof value !== "string" || !value.trim()) {
    throw new HttpError(400, "VALIDATION_ERROR", `${field} là bắt buộc`);
  }
  if (Buffer.byteLength(value) > max) {
    throw new HttpError(400, "VALIDATION_ERROR", `${field} vượt quá giới hạn`);
  }
  return value.trim();
}

function requireSource(value) {
  if (typeof value !== "string" || !value.trim()) {
    throw new HttpError(400, "VALIDATION_ERROR", "source là bắt buộc");
  }
  if (Buffer.byteLength(value) > maxSourceBytes) {
    throw new HttpError(400, "VALIDATION_ERROR", "source vượt quá giới hạn");
  }
  return value;
}

function positiveInt(value, fallback, min, max, field) {
  const parsed = Number(value ?? fallback);
  if (!Number.isInteger(parsed) || parsed < min || parsed > max) {
    throw new HttpError(400, "VALIDATION_ERROR", `${field} phải từ ${min} đến ${max}`);
  }
  return parsed;
}

function getProblemById(id) {
  return db.prepare("SELECT * FROM problems WHERE id = ? AND deleted_at IS NULL").get(id);
}

function requireUsername(value) {
  const username = requireString(value, "username", 32);
  if (!/^[a-zA-Z0-9_.-]{3,32}$/.test(username)) {
    throw new HttpError(400, "INVALID_USERNAME", "Username cần 3-32 ký tự: chữ, số, dấu chấm, gạch ngang hoặc gạch dưới");
  }
  return username;
}

function requirePassword(value, field = "password") {
  if (typeof value !== "string" || value.length < 8 || value.length > 128) {
    throw new HttpError(400, "INVALID_PASSWORD", `${field} cần từ 8 đến 128 ký tự`);
  }
  return value;
}

function applyCors(req, res) {
  const origin = req.headers.origin;
  const allowed = new Set([
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    ...String(process.env.WEB_ORIGIN || "").split(",").map((item) => item.trim()).filter(Boolean),
  ]);
  if (origin && allowed.has(origin)) res.setHeader("access-control-allow-origin", origin);
  if (origin && !allowed.has(origin) && !["GET", "HEAD", "OPTIONS"].includes(req.method || "GET")) {
    throw new HttpError(403, "ORIGIN_NOT_ALLOWED", "Origin không được phép");
  }
}

function publicTestcase(row) {
  return {
    id: row.id,
    ordinal: row.ordinal,
    input: row.input_text,
    expectedOutput: row.expected_output,
    visibility: row.hidden ? "hidden" : "sample",
    points: row.points,
  };
}

function publicSubmission(row, includeSource = false) {
  const tests = db.prepare(`
    SELECT ordinal, verdict, elapsed_ms, memory_kb, points_awarded
    FROM test_results WHERE submission_id = ? ORDER BY ordinal
  `).all(row.id);
  return {
    id: row.id,
    problemId: row.problem_id,
    problemTitle: row.problem_title || undefined,
    userId: row.user_id,
    username: row.username || undefined,
    language: row.language,
    status: row.status,
    verdict: row.verdict,
    compileOutput: row.compile_output || null,
    ...(includeSource ? { source: row.source } : {}),
    score: row.score,
    maxScore: row.max_score,
    hint: publicHint(db, row.id),
    testCount: db.prepare("SELECT COUNT(*) AS count FROM testcases WHERE problem_id = ?").get(row.problem_id).count,
    createdAt: row.created_at,
    startedAt: row.started_at,
    completedAt: row.completed_at,
    tests: tests.map((test) => ({
      ordinal: test.ordinal,
      verdict: test.verdict,
      elapsedMs: test.elapsed_ms,
      memoryKb: test.memory_kb,
      pointsAwarded: test.points_awarded,
    })),
  };
}

function parseTestcaseZip(buffer) {
  let entries;
  try {
    entries = unzipSync(new Uint8Array(buffer));
  } catch {
    throw new HttpError(400, "INVALID_ZIP", "Không đọc được file ZIP");
  }

  const pairs = new Map();
  let totalBytes = 0;
  for (const [filename, bytes] of Object.entries(entries)) {
    if (filename.endsWith("/")) continue;
    if (filename.includes("/") || filename.includes("\\")) {
      throw new HttpError(400, "INVALID_ZIP_LAYOUT", "ZIP không được chứa thư mục con");
    }
    const match = filename.match(/^(\d+)\.(in|out)$/i);
    if (!match) {
      throw new HttpError(400, "INVALID_ZIP_FILE", `File không hợp lệ: ${filename}. Chỉ chấp nhận 01.in và 01.out`);
    }
    totalBytes += bytes.byteLength;
    if (totalBytes > UNZIPPED_LIMIT) {
      throw new HttpError(413, "ZIP_TOO_LARGE", "Dữ liệu sau giải nén vượt quá 50 MB");
    }
    const ordinal = Number(match[1]);
    if (!Number.isSafeInteger(ordinal) || ordinal < 1) {
      throw new HttpError(400, "INVALID_TEST_NUMBER", `Số testcase không hợp lệ: ${filename}`);
    }
    const side = match[2].toLowerCase();
    const pair = pairs.get(ordinal) || {};
    if (pair[side] !== undefined) {
      throw new HttpError(400, "DUPLICATE_TEST_FILE", `Trùng testcase số ${ordinal}`);
    }
    pair[side] = Buffer.from(bytes).toString("utf8");
    pairs.set(ordinal, pair);
  }

  if (!pairs.size) throw new HttpError(400, "EMPTY_ZIP", "ZIP không có testcase");
  if (pairs.size > MAX_TESTS_PER_ZIP) {
    throw new HttpError(400, "TOO_MANY_TESTS", `Mỗi ZIP tối đa ${MAX_TESTS_PER_ZIP} testcase`);
  }
  for (const [ordinal, pair] of pairs) {
    if (pair.in === undefined || pair.out === undefined) {
      throw new HttpError(400, "INCOMPLETE_TEST_PAIR", `Test ${ordinal} phải có đủ file .in và .out`);
    }
  }
  return [...pairs.entries()].sort(([a], [b]) => a - b);
}

function createSubmission(user, problem, body) {
  const source = requireSource(body.source);
  const language = requireString(body.language, "language", 20);
  const allowed = JSON.parse(problem.allowed_languages);
  if (!allowed.includes(language)) {
    throw new HttpError(400, "LANGUAGE_NOT_ALLOWED", "Ngôn ngữ không được phép cho bài này");
  }
  const testCount = db.prepare("SELECT COUNT(*) AS count FROM testcases WHERE problem_id = ?").get(problem.id).count;
  if (!testCount) throw new HttpError(400, "NO_TESTCASES", "Bài toán chưa có testcase");

  const submissionId = newId("sub");
  const jobId = newId("job");
  const now = nowIso();
  db.exec("BEGIN IMMEDIATE");
  try {
    db.prepare(`
      INSERT INTO submissions (id, user_id, problem_id, language, source, status, created_at)
      VALUES (?, ?, ?, ?, ?, 'QUEUED', ?)
    `).run(submissionId, user.id, problem.id, language, source, now);
    db.prepare(`
      INSERT INTO judge_jobs (id, submission_id, status, created_at, updated_at)
      VALUES (?, ?, 'QUEUED', ?, ?)
    `).run(jobId, submissionId, now, now);
    db.exec("COMMIT");
  } catch (error) {
    db.exec("ROLLBACK");
    throw error;
  }
  return publicSubmission(db.prepare("SELECT * FROM submissions WHERE id = ?").get(submissionId));
}

async function route(req, res) {
  applyCors(req, res);
  if (req.method === "OPTIONS") return sendJson(res, 204, {});
  const url = new URL(req.url, `http://${req.headers.host || "localhost"}`);
  const pathname = decodeURIComponent(url.pathname);

  if (req.method === "GET" && pathname === "/healthz") {
    return sendJson(res, 200, { service: "platform", status: "ok" });
  }

  if (req.method === "POST" && pathname === "/api/v1/auth/login") {
    const body = await readJson(req, 16 * 1024);
    const username = requireUsername(body.username);
    const password = typeof body.password === "string" ? body.password : "";
    const user = db.prepare("SELECT * FROM users WHERE username = ? COLLATE NOCASE").get(username);
    if (!user || !user.active || !verifyPassword(password, user.password_hash)) {
      throw new HttpError(401, "INVALID_CREDENTIALS", "Username hoặc mật khẩu không đúng");
    }
    db.prepare("DELETE FROM sessions WHERE expires_at <= ?").run(nowIso());
    createSession(res, db, user.id);
    return sendJson(res, 200, { user: publicUser(user) });
  }

  if (req.method === "POST" && pathname === "/api/v1/auth/logout") {
    destroySession(req, res, db);
    return sendJson(res, 200, { loggedOut: true });
  }

  if (req.method === "GET" && pathname === "/api/v1/auth/me") {
    const user = getCurrentUser(req, db);
    return sendJson(res, 200, { user: user ? publicUser(user) : null });
  }

  if (req.method === "PATCH" && pathname === "/api/v1/auth/password") {
    const user = requireUser(req, db);
    const body = await readJson(req, 16 * 1024);
    if (!verifyPassword(String(body.currentPassword || ""), user.password_hash)) {
      throw new HttpError(400, "CURRENT_PASSWORD_INVALID", "Mật khẩu hiện tại không đúng");
    }
    const nextPassword = requirePassword(body.newPassword, "newPassword");
    db.prepare("UPDATE users SET password_hash = ?, must_change_password = 0, updated_at = ? WHERE id = ?")
      .run(hashPassword(nextPassword), nowIso(), user.id);
    db.prepare("DELETE FROM sessions WHERE user_id = ? AND id != ?").run(user.id, user.session_id);
    const updated = db.prepare("SELECT * FROM users WHERE id = ?").get(user.id);
    return sendJson(res, 200, { user: publicUser(updated) });
  }

  if (req.method === "GET" && pathname === "/api/v1/users") {
    requireAdmin(req, db);
    const rows = db.prepare(`
      SELECT u.*, COUNT(s.id) AS submission_count
      FROM users u LEFT JOIN submissions s ON s.user_id = u.id
      GROUP BY u.id ORDER BY u.created_at
    `).all();
    return sendJson(res, 200, { users: rows.map((row) => ({ ...publicUser(row), submissionCount: row.submission_count })) });
  }

  if (req.method === "POST" && pathname === "/api/v1/users") {
    requireAdmin(req, db);
    const body = await readJson(req, 16 * 1024);
    const username = requireUsername(body.username);
    const password = requirePassword(body.password);
    const role = body.role === "ADMIN" ? "ADMIN" : "USER";
    const id = newId("usr");
    const now = nowIso();
    try {
      db.prepare(`
        INSERT INTO users (id, username, password_hash, role, active, must_change_password, created_at, updated_at)
        VALUES (?, ?, ?, ?, 1, 1, ?, ?)
      `).run(id, username, hashPassword(password), role, now, now);
    } catch (error) {
      if (String(error).includes("UNIQUE")) throw new HttpError(409, "USERNAME_EXISTS", "Username đã tồn tại");
      throw error;
    }
    return sendJson(res, 201, { user: publicUser(db.prepare("SELECT * FROM users WHERE id = ?").get(id)) });
  }

  const userMatch = pathname.match(/^\/api\/v1\/users\/([^/]+)$/);
  if (userMatch && req.method === "PATCH") {
    const admin = requireAdmin(req, db);
    const existing = db.prepare("SELECT * FROM users WHERE id = ?").get(userMatch[1]);
    if (!existing) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy user");
    const body = await readJson(req, 16 * 1024);
    const role = body.role === "ADMIN" || body.role === "USER" ? body.role : existing.role;
    const active = typeof body.active === "boolean" ? Number(body.active) : existing.active;
    if (existing.id === admin.id && (role !== "ADMIN" || !active)) {
      throw new HttpError(400, "CANNOT_LOCK_SELF", "Admin không thể tự hạ quyền hoặc khóa tài khoản của mình");
    }
    const passwordHash = body.password === undefined ? existing.password_hash : hashPassword(requirePassword(body.password));
    const mustChange = body.password === undefined ? existing.must_change_password : 1;
    db.prepare(`
      UPDATE users SET role = ?, active = ?, password_hash = ?, must_change_password = ?, updated_at = ? WHERE id = ?
    `).run(role, active, passwordHash, mustChange, nowIso(), existing.id);
    if (!active || body.password !== undefined) db.prepare("DELETE FROM sessions WHERE user_id = ?").run(existing.id);
    return sendJson(res, 200, { user: publicUser(db.prepare("SELECT * FROM users WHERE id = ?").get(existing.id)) });
  }

  if (req.method === "GET" && pathname === "/api/v1/problems") {
    const rows = db.prepare(`
      SELECT p.*, COUNT(t.id) AS test_count, COALESCE(SUM(t.points), 0) AS total_points
      FROM problems p LEFT JOIN testcases t ON t.problem_id = p.id
      WHERE p.deleted_at IS NULL AND p.status <> 'chat'
      GROUP BY p.id ORDER BY p.created_at DESC
    `).all();
    return sendJson(res, 200, {
      problems: rows.map((row) => ({
        ...mapProblem(row),
        testCount: row.test_count,
        totalPoints: row.total_points,
      })),
    });
  }

  if (req.method === "POST" && pathname === "/api/v1/problems") {
    requireAdmin(req, db);
    const body = await readJson(req);
    const id = newId("prb");
    const title = requireString(body.title, "title", 200);
    const statement = requireString(body.statement, "statement");
    const now = nowIso();
    db.prepare(`
      INSERT INTO problems (
        id, slug, title, statement, time_limit_ms, memory_limit_mb,
        checker_type, allowed_languages, status, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'published', ?, ?)
    `).run(
      id,
      id,
      title,
      statement,
      positiveInt(body.timeLimitMs, 1000, 50, 30_000, "timeLimitMs"),
      positiveInt(body.memoryLimitMb, 256, 16, 2048, "memoryLimitMb"),
      body.checkerType === "exact" ? "exact" : "token",
      JSON.stringify(body.allowedLanguages || ["python3", "cpp20", "c", "java"]),
      now,
      now,
    );
    return sendJson(res, 201, { problem: mapProblem(getProblemById(id)) });
  }

  const problemMatch = pathname.match(/^\/api\/v1\/problems\/([^/]+)$/);
  if (problemMatch && req.method === "GET") {
    const row = getProblemById(problemMatch[1]);
    if (!row) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy bài toán");
    const stats = db.prepare(`
      SELECT COUNT(*) AS test_count, COALESCE(SUM(points), 0) AS total_points
      FROM testcases WHERE problem_id = ?
    `).get(row.id);
    const samples = db.prepare(`
      SELECT * FROM testcases WHERE problem_id = ? AND hidden = 0 ORDER BY ordinal
    `).all(row.id);
    return sendJson(res, 200, {
      problem: {
        ...mapProblem(row),
        testCount: stats.test_count,
        totalPoints: stats.total_points,
        samples: samples.map(publicTestcase),
      },
    });
  }

  if (problemMatch && req.method === "PATCH") {
    requireAdmin(req, db);
    const existing = getProblemById(problemMatch[1]);
    if (!existing) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy bài toán");
    const body = await readJson(req);
    db.prepare(`
      UPDATE problems SET title = ?, statement = ?, time_limit_ms = ?, memory_limit_mb = ?,
        checker_type = ?, updated_at = ? WHERE id = ?
    `).run(
      body.title !== undefined ? requireString(body.title, "title", 200) : existing.title,
      body.statement !== undefined ? requireString(body.statement, "statement") : existing.statement,
      positiveInt(body.timeLimitMs, existing.time_limit_ms, 50, 30_000, "timeLimitMs"),
      positiveInt(body.memoryLimitMb, existing.memory_limit_mb, 16, 2048, "memoryLimitMb"),
      body.checkerType === "exact" ? "exact" : body.checkerType === "token" ? "token" : existing.checker_type,
      nowIso(),
      existing.id,
    );
    return sendJson(res, 200, { problem: mapProblem(getProblemById(existing.id)) });
  }

  if (problemMatch && req.method === "DELETE") {
    requireAdmin(req, db);
    const existing = getProblemById(problemMatch[1]);
    if (!existing) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy bài toán");
    const now = nowIso();
    db.prepare("UPDATE problems SET deleted_at = ?, updated_at = ? WHERE id = ?").run(now, now, existing.id);
    return sendJson(res, 200, { deleted: true });
  }

  const testcasesMatch = pathname.match(/^\/api\/v1\/problems\/([^/]+)\/testcases$/);
  if (testcasesMatch && req.method === "GET") {
    requireAdmin(req, db);
    const problem = getProblemById(testcasesMatch[1]);
    if (!problem) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy bài toán");
    const rows = db.prepare("SELECT * FROM testcases WHERE problem_id = ? ORDER BY ordinal").all(problem.id);
    return sendJson(res, 200, { testcases: rows.map(publicTestcase) });
  }

  if (testcasesMatch && req.method === "POST") {
    requireAdmin(req, db);
    const problem = getProblemById(testcasesMatch[1]);
    if (!problem) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy bài toán");
    const body = await readJson(req, TESTCASE_JSON_LIMIT);
    const ordinal = positiveInt(body.ordinal, undefined, 1, 1_000_000, "ordinal");
    const id = newId("tst");
    db.prepare(`
      INSERT INTO testcases (id, problem_id, ordinal, input_text, expected_output, hidden, points, created_at)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      id,
      problem.id,
      ordinal,
      String(body.input || ""),
      String(body.expectedOutput || ""),
      body.visibility === "sample" ? 0 : 1,
      positiveInt(body.points, 1, 0, 1_000_000, "points"),
      nowIso(),
    );
    return sendJson(res, 201, { testcase: publicTestcase(db.prepare("SELECT * FROM testcases WHERE id = ?").get(id)) });
  }

  const zipMatch = pathname.match(/^\/api\/v1\/problems\/([^/]+)\/testcases\/bulk$/);
  if (zipMatch && req.method === "POST") {
    requireAdmin(req, db);
    const problem = getProblemById(zipMatch[1]);
    if (!problem) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy bài toán");
    const buffer = await readBuffer(req, ZIP_LIMIT);
    const pairs = parseTestcaseZip(buffer);
    const existing = db.prepare("SELECT ordinal, id FROM testcases WHERE problem_id = ?").all(problem.id);
    const byOrdinal = new Map(existing.map((row) => [row.ordinal, row.id]));
    const insert = db.prepare(`
      INSERT INTO testcases (id, problem_id, ordinal, input_text, expected_output, hidden, points, created_at)
      VALUES (?, ?, ?, ?, ?, 1, 1, ?)
    `);
    const update = db.prepare("UPDATE testcases SET input_text = ?, expected_output = ? WHERE id = ?");
    let created = 0;
    let updated = 0;
    db.exec("BEGIN IMMEDIATE");
    try {
      for (const [ordinal, pair] of pairs) {
        const existingId = byOrdinal.get(ordinal);
        if (existingId) {
          update.run(pair.in, pair.out, existingId);
          updated += 1;
        } else {
          insert.run(newId("tst"), problem.id, ordinal, pair.in, pair.out, nowIso());
          created += 1;
        }
      }
      db.exec("COMMIT");
    } catch (error) {
      db.exec("ROLLBACK");
      throw error;
    }
    return sendJson(res, 201, { imported: pairs.length, created, updated });
  }

  const testcaseMatch = pathname.match(/^\/api\/v1\/testcases\/([^/]+)$/);
  if (testcaseMatch && req.method === "PATCH") {
    requireAdmin(req, db);
    const existing = db.prepare("SELECT * FROM testcases WHERE id = ?").get(testcaseMatch[1]);
    if (!existing) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy testcase");
    const body = await readJson(req, TESTCASE_JSON_LIMIT);
    const visibility = body.visibility === "sample" ? 0 : body.visibility === "hidden" ? 1 : existing.hidden;
    const points = positiveInt(body.points, existing.points, 0, 1_000_000, "points");
    const ordinal = positiveInt(body.ordinal, existing.ordinal, 1, 1_000_000, "ordinal");
    const input = body.input === undefined ? existing.input_text : String(body.input);
    const expectedOutput = body.expectedOutput === undefined ? existing.expected_output : String(body.expectedOutput);
    try {
      db.prepare(`
        UPDATE testcases SET ordinal = ?, input_text = ?, expected_output = ?, hidden = ?, points = ? WHERE id = ?
      `).run(ordinal, input, expectedOutput, visibility, points, existing.id);
    } catch (error) {
      if (String(error).includes("UNIQUE")) throw new HttpError(409, "ORDINAL_EXISTS", `Testcase số ${ordinal} đã tồn tại`);
      throw error;
    }
    return sendJson(res, 200, { testcase: publicTestcase(db.prepare("SELECT * FROM testcases WHERE id = ?").get(existing.id)) });
  }

  if (testcaseMatch && req.method === "DELETE") {
    requireAdmin(req, db);
    const result = db.prepare("DELETE FROM testcases WHERE id = ?").run(testcaseMatch[1]);
    if (!result.changes) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy testcase");
    return sendJson(res, 200, { deleted: true });
  }

  if (req.method === "POST" && pathname === "/api/v1/submissions") {
    const user = requireUser(req, db);
    const body = await readJson(req, maxSourceBytes + 16 * 1024);
    const problemId = requireString(body.problemId, "problemId", 80);
    const problem = getProblemById(problemId);
    if (!problem) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy bài toán");
    return sendJson(res, 202, { submission: createSubmission(user, problem, body) });
  }

  const chatSubmissionMatch = pathname.match(/^\/api\/v1\/chats\/([^/]+)\/submissions$/);
  if (chatSubmissionMatch && req.method === "POST") {
    const user = requireUser(req, db);
    const body = await readJson(req, maxSourceBytes + 16 * 1024);
    const problem = await problemForChat(db, chatSubmissionMatch[1], user);
    return sendJson(res, 202, { submission: createSubmission(user, problem, body) });
  }

  if (req.method === "GET" && pathname === "/api/v1/submissions") {
    const user = requireUser(req, db);
    const limit = Math.min(100, Math.max(1, Number(url.searchParams.get("limit") || 30)));
    const rows = user.role === "ADMIN"
      ? db.prepare(`
          SELECT s.*, p.title AS problem_title, u.username FROM submissions s
          JOIN problems p ON p.id = s.problem_id JOIN users u ON u.id = s.user_id
          ORDER BY s.created_at DESC LIMIT ?
        `).all(limit)
      : db.prepare(`
          SELECT s.*, p.title AS problem_title, u.username FROM submissions s
          JOIN problems p ON p.id = s.problem_id JOIN users u ON u.id = s.user_id
          WHERE s.user_id = ? ORDER BY s.created_at DESC LIMIT ?
        `).all(user.id, limit);
    return sendJson(res, 200, { submissions: rows.map(publicSubmission) });
  }

  if (req.method === "GET" && pathname === "/api/v1/queue") {
    const user = requireUser(req, db);
    const rows = user.role === "ADMIN"
      ? db.prepare(`
          SELECT s.*, p.title AS problem_title, u.username FROM submissions s
          JOIN problems p ON p.id = s.problem_id JOIN users u ON u.id = s.user_id
          WHERE s.status IN ('QUEUED', 'COMPILING', 'RUNNING') ORDER BY s.created_at
        `).all()
      : db.prepare(`
          SELECT s.*, p.title AS problem_title, u.username FROM submissions s
          JOIN problems p ON p.id = s.problem_id JOIN users u ON u.id = s.user_id
          WHERE s.user_id = ? AND s.status IN ('QUEUED', 'COMPILING', 'RUNNING') ORDER BY s.created_at
        `).all(user.id);
    return sendJson(res, 200, { submissions: rows.map(publicSubmission) });
  }

  const rejudgeMatch = pathname.match(/^\/api\/v1\/submissions\/([^/]+)\/rejudge$/);
  if (rejudgeMatch && req.method === "POST") {
    requireAdmin(req, db);
    const row = db.prepare("SELECT id, status FROM submissions WHERE id = ?").get(rejudgeMatch[1]);
    if (!row) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy submission");
    if (["QUEUED", "COMPILING", "RUNNING"].includes(row.status)) {
      throw new HttpError(409, "IN_PROGRESS", "Submission đang được chấm");
    }
    const now = nowIso();
    db.exec("BEGIN IMMEDIATE");
    try {
      db.prepare("DELETE FROM test_results WHERE submission_id = ?").run(row.id);
      ensureHintTable(db);
      db.prepare("DELETE FROM hint_interactions WHERE submission_id = ?").run(row.id);
      db.prepare("UPDATE submissions SET status = 'QUEUED', verdict = NULL, score = 0, compile_output = NULL, started_at = NULL, completed_at = NULL WHERE id = ?").run(row.id);
      db.prepare(`
        UPDATE judge_jobs SET status = 'QUEUED', attempts = 0, last_error = NULL, lease_owner = NULL,
          lease_until = NULL, updated_at = ? WHERE submission_id = ?
      `).run(now, row.id);
      db.exec("COMMIT");
    } catch (error) {
      db.exec("ROLLBACK");
      throw error;
    }
    return sendJson(res, 202, { submission: publicSubmission(db.prepare("SELECT * FROM submissions WHERE id = ?").get(row.id)) });
  }

  const submissionMatch = pathname.match(/^\/api\/v1\/submissions\/([^/]+)$/);
  if (submissionMatch && req.method === "GET") {
    const user = requireUser(req, db);
    const row = db.prepare(`
      SELECT s.*, p.title AS problem_title, u.username FROM submissions s
      JOIN problems p ON p.id = s.problem_id JOIN users u ON u.id = s.user_id
      WHERE s.id = ?
    `).get(submissionMatch[1]);
    if (!row) throw new HttpError(404, "NOT_FOUND", "Không tìm thấy submission");
    if (user.role !== "ADMIN" && row.user_id !== user.id) {
      throw new HttpError(403, "FORBIDDEN", "Bạn không có quyền xem submission này");
    }
    return sendJson(res, 200, { submission: publicSubmission(row, true) });
  }

  return sendJson(res, 404, { error: { code: "NOT_FOUND", message: "Không tìm thấy endpoint" } });
}

export function createPlatformServer() {
  return http.createServer((req, res) => route(req, res).catch((error) => handleHttpError(res, error)));
}

if (process.argv[1] && import.meta.filename === process.argv[1]) {
  const platformHost = process.env.PLATFORM_HOST || "127.0.0.1";
  createPlatformServer().listen(platformPort, platformHost, () => {
    console.log(`Platform service: http://${platformHost}:${platformPort}`);
  });
}
