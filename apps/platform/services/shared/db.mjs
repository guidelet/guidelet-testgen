import fs from "node:fs";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { adminPassword, adminUsername, adminUsesTemporaryPassword, dbPath } from "./config.mjs";
import { hashPassword } from "./passwords.mjs";

const schema = `
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL COLLATE NOCASE UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('ADMIN', 'USER')),
  active INTEGER NOT NULL DEFAULT 1,
  must_change_password INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS problems (
  id TEXT PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  statement TEXT NOT NULL,
  time_limit_ms INTEGER NOT NULL DEFAULT 1000,
  memory_limit_mb INTEGER NOT NULL DEFAULT 256,
  checker_type TEXT NOT NULL DEFAULT 'token',
  allowed_languages TEXT NOT NULL DEFAULT '["python3","cpp20","c","java"]',
  status TEXT NOT NULL DEFAULT 'published',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS testcases (
  id TEXT PRIMARY KEY,
  problem_id TEXT NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL,
  input_text TEXT NOT NULL,
  expected_output TEXT NOT NULL,
  hidden INTEGER NOT NULL DEFAULT 1,
  points INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  UNIQUE(problem_id, ordinal)
);

CREATE TABLE IF NOT EXISTS submissions (
  id TEXT PRIMARY KEY,
  user_id TEXT REFERENCES users(id),
  problem_id TEXT NOT NULL REFERENCES problems(id),
  language TEXT NOT NULL,
  source TEXT NOT NULL,
  status TEXT NOT NULL,
  verdict TEXT,
  compile_output TEXT,
  score INTEGER NOT NULL DEFAULT 0,
  max_score INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  started_at TEXT,
  completed_at TEXT
);

CREATE TABLE IF NOT EXISTS judge_jobs (
  id TEXT PRIMARY KEY,
  submission_id TEXT NOT NULL UNIQUE REFERENCES submissions(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  lease_owner TEXT,
  lease_until TEXT,
  last_error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS test_results (
  id TEXT PRIMARY KEY,
  submission_id TEXT NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
  testcase_id TEXT NOT NULL REFERENCES testcases(id),
  ordinal INTEGER NOT NULL,
  verdict TEXT NOT NULL,
  elapsed_ms INTEGER NOT NULL DEFAULT 0,
  memory_kb INTEGER,
  stdout_preview TEXT,
  stderr_preview TEXT,
  points_awarded INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  UNIQUE(submission_id, testcase_id)
);

CREATE INDEX IF NOT EXISTS idx_testcases_problem_ordinal
ON testcases(problem_id, ordinal);

CREATE INDEX IF NOT EXISTS idx_submissions_problem_created
ON submissions(problem_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_sessions_user_expires
ON sessions(user_id, expires_at);

CREATE INDEX IF NOT EXISTS idx_judge_jobs_status_created
ON judge_jobs(status, created_at);

CREATE INDEX IF NOT EXISTS idx_test_results_submission_ordinal
ON test_results(submission_id, ordinal);
`;

let singleton;

export function nowIso() {
  return new Date().toISOString();
}

export function newId(prefix) {
  return `${prefix}_${crypto.randomUUID().replaceAll("-", "")}`;
}

export function openDb(options = {}) {
  const filename = options.path || dbPath;
  fs.mkdirSync(path.dirname(filename), { recursive: true });
  const db = new DatabaseSync(filename);
  db.exec("PRAGMA busy_timeout = 5000; PRAGMA foreign_keys = ON;");
  try {
    db.exec("PRAGMA journal_mode = WAL;");
  } catch (error) {
    // Another service may be enabling WAL during a simultaneous local startup.
    if (!String(error).includes("database is locked")) throw error;
  }
  db.exec(schema);
  ensureColumn(db, "testcases", "points", "INTEGER NOT NULL DEFAULT 1");
  ensureColumn(db, "submissions", "user_id", "TEXT REFERENCES users(id)");
  ensureColumn(db, "submissions", "score", "INTEGER NOT NULL DEFAULT 0");
  ensureColumn(db, "submissions", "max_score", "INTEGER NOT NULL DEFAULT 0");
  ensureColumn(db, "test_results", "points_awarded", "INTEGER NOT NULL DEFAULT 0");
  db.prepare("UPDATE problems SET allowed_languages = ? WHERE allowed_languages = ?")
    .run('["python3","cpp20","c","java"]', '["python3","cpp20"]');
  const admin = seedAdmin(db);
  db.prepare("UPDATE submissions SET user_id = ? WHERE user_id IS NULL").run(admin.id);
  db.exec(`
    CREATE INDEX IF NOT EXISTS idx_submissions_user_created
    ON submissions(user_id, created_at DESC);
    PRAGMA optimize;
  `);
  if (options.seed !== false) seedDatabase(db);
  return db;
}

function seedAdmin(db) {
  const existing = db.prepare("SELECT id FROM users WHERE username = ? COLLATE NOCASE").get(adminUsername);
  if (existing) return existing;
  const id = newId("usr");
  const now = nowIso();
  try {
    db.prepare(`
      INSERT INTO users (id, username, password_hash, role, active, must_change_password, created_at, updated_at)
      VALUES (?, ?, ?, 'ADMIN', 1, ?, ?, ?)
    `).run(id, adminUsername, hashPassword(adminPassword), adminUsesTemporaryPassword ? 1 : 0, now, now);
    console.log(`[auth] Created admin account: ${adminUsername}${adminUsesTemporaryPassword ? " (temporary local password)" : ""}`);
    return { id };
  } catch (error) {
    if (!String(error).includes("UNIQUE")) throw error;
    return db.prepare("SELECT id FROM users WHERE username = ? COLLATE NOCASE").get(adminUsername);
  }
}

function ensureColumn(db, table, column, definition) {
  const columns = db.prepare(`PRAGMA table_info(${table})`).all();
  if (!columns.some((item) => item.name === column)) {
    db.exec(`ALTER TABLE ${table} ADD COLUMN ${column} ${definition}`);
  }
}

export function getDb() {
  singleton ??= openDb();
  return singleton;
}

export function seedDatabase(db) {
  const exists = db.prepare("SELECT id FROM problems WHERE slug = ?").get("tong-hai-so");
  if (exists) return;

  const problemId = newId("prb");
  const createdAt = nowIso();
  db.prepare(`
    INSERT INTO problems (
      id, slug, title, statement, time_limit_ms, memory_limit_mb,
      checker_type, allowed_languages, status, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
  `).run(
    problemId,
    "tong-hai-so",
    "Tổng hai số",
    "Cho hai số nguyên a và b. Hãy in ra tổng a + b.\n\nInput: Một dòng gồm hai số nguyên.\n\nOutput: Tổng của hai số.",
    1000,
    256,
    "token",
    JSON.stringify(["python3", "cpp20", "c", "java"]),
    "published",
    createdAt,
    createdAt,
  );

  const insertTest = db.prepare(`
    INSERT INTO testcases (id, problem_id, ordinal, input_text, expected_output, hidden, created_at)
    VALUES (?, ?, ?, ?, ?, 1, ?)
  `);
  insertTest.run(newId("tst"), problemId, 1, "1 2\n", "3\n", createdAt);
  insertTest.run(newId("tst"), problemId, 2, "-5 8\n", "3\n", createdAt);
  insertTest.run(newId("tst"), problemId, 3, "1000000000 1000000000\n", "2000000000\n", createdAt);
}

export function mapProblem(row) {
  if (!row) return null;
  return {
    id: row.id,
    title: row.title,
    statement: row.statement,
    timeLimitMs: row.time_limit_ms,
    memoryLimitMb: row.memory_limit_mb,
    checkerType: row.checker_type,
    allowedLanguages: JSON.parse(row.allowed_languages),
    status: row.status,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
  };
}
