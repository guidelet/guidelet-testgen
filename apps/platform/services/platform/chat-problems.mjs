// Publish a chat's certified suite (from the Testcase API) as a hidden Platform
// problem, so AI-generated problems are judged by the same queue and worker.
import { call } from "../judge/testgen.mjs";
import { newId, nowIso } from "../shared/db.mjs";
import { HttpError } from "../shared/http.mjs";

const CHAT_ID = /^[A-Za-z0-9_-]{1,80}$/u;

export function ensureImportTable(db) {
  db.exec(`CREATE TABLE IF NOT EXISTS testgen_imports (
    problem_id TEXT PRIMARY KEY REFERENCES problems(id),
    source_problem_id TEXT NOT NULL,
    report_path TEXT NOT NULL,
    suite_sha256 TEXT NOT NULL,
    oracle_metrics TEXT NOT NULL,
    imported_at TEXT NOT NULL
  )`);
}

async function fetchSuite(chatId, user) {
  try {
    if (user.role !== "ADMIN") {
      // Ownership check as the product user; 404 for chats owned by someone else.
      await call("GET", `/v1/chats/${chatId}`, undefined, { "x-product-user-id": user.id });
    }
    return await call("GET", `/v1/chats/${chatId}/suite/export`);
  } catch (error) {
    if (error.status === 404) throw new HttpError(404, "NOT_FOUND", "Chat chưa có bộ test đã chứng nhận");
    if (error.status === 409) throw new HttpError(409, "SUITE_UNAVAILABLE", "Bộ test của chat chưa dùng được để chấm");
    throw new HttpError(503, "TESTGEN_UNAVAILABLE", "Không lấy được bộ test từ Testcase API");
  }
}

/** Import (idempotently, by suite hash) and return the Platform problem for a chat. */
export async function problemForChat(db, chatId, user) {
  if (!CHAT_ID.test(chatId)) throw new HttpError(400, "INVALID_CHAT", "Mã chat không hợp lệ");
  const suite = await fetchSuite(chatId, user);
  if (!Array.isArray(suite.cases) || !suite.cases.length || !/^[a-f0-9]{64}$/u.test(suite.suite_sha256)) {
    throw new HttpError(503, "TESTGEN_UNAVAILABLE", "Bộ test trả về không hợp lệ");
  }
  ensureImportTable(db);
  // One problem per suite version: a regenerated suite never rewrites old submissions.
  const slug = `chat-${chatId}-${suite.suite_sha256.slice(0, 12)}`;
  const existing = db.prepare("SELECT * FROM problems WHERE slug = ?").get(slug);
  if (existing) return existing;
  const id = newId("prb");
  const now = nowIso();
  db.exec("BEGIN IMMEDIATE");
  try {
    const raced = db.prepare("SELECT * FROM problems WHERE slug = ?").get(slug);
    if (raced) {
      db.exec("COMMIT");
      return raced;
    }
    db.prepare(`
      INSERT INTO problems (id, slug, title, statement, time_limit_ms, memory_limit_mb, checker_type,
        allowed_languages, status, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, ?, ?, '["python3","cpp20","c","java"]', 'chat', ?, ?)
    `).run(id, slug, suite.title || chatId, suite.statement || "", suite.time_limit_ms, suite.memory_limit_mb,
      String(suite.checker_type || "TOKEN").toLowerCase(), now, now);
    const insert = db.prepare(`
      INSERT INTO testcases (id, problem_id, ordinal, input_text, expected_output, hidden, points, created_at)
      VALUES (?, ?, ?, ?, ?, 1, 1, ?)
    `);
    suite.cases.forEach((testcase, index) => insert.run(newId("tst"), id, index + 1, testcase.input, testcase.expected, now));
    db.prepare("INSERT INTO testgen_imports VALUES (?, ?, ?, ?, ?, ?)")
      .run(id, chatId, `chat:${chatId}:${suite.suite_id}`, suite.suite_sha256, "{}", now);
    db.exec("COMMIT");
  } catch (error) {
    db.exec("ROLLBACK");
    throw error;
  }
  return db.prepare("SELECT * FROM problems WHERE id = ?").get(id);
}
