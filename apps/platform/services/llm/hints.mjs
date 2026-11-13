// Asynchronous hint generation after judging, with an interaction log for
// evaluation (CH3) and the RL policy (CH4). Hidden test data never enters a prompt.
import { newId, nowIso } from "../shared/db.mjs";

export const HINT_LEVELS = {
  1: "Gợi ý hướng: chỉ ra khía cạnh nên xem lại (ví dụ trường hợp biên, độ phức tạp), không nêu cách sửa.",
  2: "Gợi ý cụ thể: chỉ ra phần logic có khả năng sai và câu hỏi gợi mở giúp người học tự tìm lỗi.",
  3: "Gợi ý chi tiết: mô tả các bước thuật toán đúng bằng lời, không viết code hay mã giả.",
};

const prepared = new WeakSet();

export function ensureHintTable(db) {
  if (prepared.has(db)) return;
  prepared.add(db);
  db.exec(`
    CREATE TABLE IF NOT EXISTS hint_interactions (
      id TEXT PRIMARY KEY,
      submission_id TEXT NOT NULL UNIQUE REFERENCES submissions(id) ON DELETE CASCADE,
      user_id TEXT,
      problem_id TEXT NOT NULL,
      status TEXT NOT NULL CHECK(status IN ('PENDING','RUNNING','DONE','BLOCKED','FAILED','DISABLED')),
      level INTEGER,
      policy TEXT,
      learner_state TEXT,
      model TEXT,
      prompt_sha256 TEXT,
      hint_text TEXT,
      leak_reason TEXT,
      attempts INTEGER NOT NULL DEFAULT 0,
      latency_ms INTEGER,
      error TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      completed_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_hint_interactions_status ON hint_interactions(status, created_at);
  `);
}

/** Queue a hint after a judged submission; accepted submissions need none. */
export function requestHint(db, submissionId) {
  ensureHintTable(db);
  const row = db.prepare("SELECT id, user_id, problem_id, verdict FROM submissions WHERE id = ?").get(submissionId);
  if (!row || row.verdict === "AC" || row.verdict === "IE") return null;
  const now = nowIso();
  db.prepare(`
    INSERT INTO hint_interactions (id, submission_id, user_id, problem_id, status, created_at, updated_at)
    VALUES (?, ?, ?, ?, 'PENDING', ?, ?)
    ON CONFLICT(submission_id) DO UPDATE SET status = 'PENDING', hint_text = NULL, leak_reason = NULL,
      error = NULL, completed_at = NULL, updated_at = excluded.updated_at
  `).run(newId("hint"), row.id, row.user_id, row.problem_id, now, now);
  return row.id;
}

/** Learner state from objective signals only: this user's history on this problem. */
export function learnerState(db, submission) {
  const history = db.prepare(`
    SELECT verdict FROM submissions
    WHERE user_id IS ? AND problem_id = ? AND created_at <= ? AND verdict IS NOT NULL
    ORDER BY created_at DESC LIMIT 20
  `).all(submission.user_id, submission.problem_id, submission.created_at);
  let failStreak = 0;
  for (const row of history) {
    if (row.verdict === "AC") break;
    failStreak += 1;
  }
  const tests = db.prepare("SELECT verdict FROM test_results WHERE submission_id = ?").all(submission.id);
  const passed = tests.filter((test) => test.verdict === "AC").length;
  return {
    attempts: history.length,
    fail_streak: failStreak,
    solved_before: history.some((row) => row.verdict === "AC"),
    verdict: submission.verdict,
    pass_rate: tests.length ? passed / tests.length : 0,
  };
}

/** Default rule policy; replaced by the RL policy when HINT_POLICY_URL is set. */
export function rulePolicy(state) {
  if (state.verdict === "CE") return 1;
  if (state.fail_streak >= 4) return 3;
  if (state.fail_streak >= 2 || state.pass_rate < 0.5) return 2;
  return 1;
}

export function buildPrompt(problem, submission, state, level) {
  const tests = submission.tests
    .map((test) => `#${test.ordinal}: ${test.verdict}`)
    .join(", ");
  return [
    {
      role: "system",
      content:
        "Bạn là trợ giảng lập trình. Trả lời bằng tiếng Việt, ngắn gọn (tối đa 120 từ). " +
        "TUYỆT ĐỐI không viết code, mã giả, hay sửa trực tiếp dòng code của người học. " +
        "Không đoán nội dung test ẩn. " + HINT_LEVELS[level],
    },
    {
      role: "user",
      content: [
        `Đề bài:\n${problem.statement.slice(0, 6000)}`,
        `Ngôn ngữ: ${submission.language}`,
        `Code người học:\n${submission.source.slice(0, 8000)}`,
        `Kết quả chấm: ${submission.verdict}${submission.compile_output ? `\nLỗi biên dịch:\n${submission.compile_output.slice(0, 1500)}` : ""}`,
        `Kết quả từng test (chỉ verdict): ${tests || "không có"}`,
        `Số lần nộp gần đây: ${state.attempts}, sai liên tiếp: ${state.fail_streak}`,
        `Cấp gợi ý: ${level}`,
      ].join("\n\n"),
    },
  ];
}

const CODE_PATTERNS = [
  /```/u,
  /#include\s*</u,
  /\b(def|class)\s+\w+\s*\(/u,
  /\b(int|long|void|public|static)\s+\w+\s*\(.*\)\s*\{/u,
  /\bfor\s*\(.*;.*;.*\)/u,
  /\bprint\s*\(|\bcout\s*<<|\bprintf\s*\(|System\.out\./u,
];

/** Second guard besides the prompt: reject hints that contain code. */
export function leakReason(text) {
  for (const pattern of CODE_PATTERNS) if (pattern.test(text)) return `code pattern ${pattern}`;
  const codeLike = text.split("\n").filter((line) => /[;{}]\s*$/u.test(line.trim())).length;
  if (codeLike >= 2) return "code-like lines";
  return null;
}

async function choosePolicyLevel(state) {
  const url = process.env.HINT_POLICY_URL;
  if (!url) return { level: rulePolicy(state), policy: "rule-v1" };
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ state }),
      signal: AbortSignal.timeout(5_000),
    });
    const payload = await response.json();
    if (response.ok && [1, 2, 3].includes(payload.level)) return { level: payload.level, policy: payload.policy || "external" };
  } catch {
    // Fall back to the rule policy; the log records which policy decided.
  }
  return { level: rulePolicy(state), policy: "rule-v1-fallback" };
}

export async function ollamaChat(messages) {
  const url = (process.env.HINT_OLLAMA_URL || "http://127.0.0.1:11434").replace(/\/+$/, "");
  const response = await fetch(`${url}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model: process.env.HINT_MODEL, messages, stream: false, options: { temperature: 0.3 } }),
    signal: AbortSignal.timeout(Number(process.env.HINT_TIMEOUT_MS || 120_000)),
  });
  if (!response.ok) throw new Error(`Ollama ${response.status}: ${(await response.text()).slice(0, 300)}`);
  const payload = await response.json();
  return String(payload.message?.content || "").trim();
}

function claimHint(db) {
  const now = nowIso();
  db.exec("BEGIN IMMEDIATE");
  try {
    const row = db.prepare(`
      SELECT * FROM hint_interactions
      WHERE status = 'PENDING' OR (status = 'RUNNING' AND updated_at < ?)
      ORDER BY created_at LIMIT 1
    `).get(new Date(Date.now() - 5 * 60_000).toISOString());
    if (row) {
      db.prepare("UPDATE hint_interactions SET status = 'RUNNING', attempts = attempts + 1, updated_at = ? WHERE id = ?")
        .run(now, row.id);
    }
    db.exec("COMMIT");
    return row;
  } catch (error) {
    db.exec("ROLLBACK");
    throw error;
  }
}

/** Process one pending hint. Returns false when the queue is empty. */
export async function processNextHint(db, generate = ollamaChat) {
  ensureHintTable(db);
  const row = claimHint(db);
  if (!row) return false;
  const finish = (fields) => {
    const keys = Object.keys(fields);
    db.prepare(`UPDATE hint_interactions SET ${keys.map((key) => `${key} = ?`).join(", ")}, updated_at = ?, completed_at = ? WHERE id = ?`)
      .run(...keys.map((key) => fields[key]), nowIso(), nowIso(), row.id);
  };
  if (!process.env.HINT_MODEL && generate === ollamaChat) {
    finish({ status: "DISABLED", error: "HINT_MODEL is not configured" });
    return true;
  }
  const submission = db.prepare("SELECT * FROM submissions WHERE id = ?").get(row.submission_id);
  const problem = db.prepare("SELECT * FROM problems WHERE id = ?").get(row.problem_id);
  submission.tests = db.prepare("SELECT ordinal, verdict FROM test_results WHERE submission_id = ? ORDER BY ordinal").all(submission.id);
  const state = learnerState(db, submission);
  const { level, policy } = await choosePolicyLevel(state);
  const messages = buildPrompt(problem, submission, state, level);
  const promptHash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(messages)));
  const base = {
    level,
    policy,
    learner_state: JSON.stringify(state),
    model: process.env.HINT_MODEL || "injected",
    prompt_sha256: Buffer.from(promptHash).toString("hex"),
  };
  const started = performance.now();
  try {
    let text = await generate(messages);
    let reason = leakReason(text);
    if (reason) {
      // One retry with an explicit reminder, then block rather than show code.
      text = await generate([...messages, { role: "assistant", content: text }, {
        role: "user", content: "Câu trả lời trên có code. Viết lại chỉ bằng lời, không có code hay mã giả.",
      }]);
      reason = leakReason(text);
    }
    finish({
      ...base,
      status: reason ? "BLOCKED" : "DONE",
      hint_text: text.slice(0, 4000),
      leak_reason: reason,
      latency_ms: Math.round(performance.now() - started),
      error: null,
    });
  } catch (error) {
    finish({ ...base, status: "FAILED", error: String(error.message || error).slice(0, 1000), latency_ms: Math.round(performance.now() - started) });
  }
  return true;
}

/** What the learner may see: only finished, unblocked hint text. */
export function publicHint(db, submissionId) {
  ensureHintTable(db);
  const row = db.prepare("SELECT status, level, hint_text FROM hint_interactions WHERE submission_id = ?").get(submissionId);
  if (!row) return null;
  return { status: row.status, level: row.level, text: row.status === "DONE" ? row.hint_text : null };
}
