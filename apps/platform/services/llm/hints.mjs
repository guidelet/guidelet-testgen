// Asynchronous hint generation after judging, with an interaction log for
// evaluation (CH3) and the RL policy (CH4). Hidden test data never enters a prompt.
import { newId, nowIso } from "../shared/db.mjs";

export const HINT_LEVELS = {
  1: "CẤP 1 (định hướng): tối đa 2 câu. Chỉ nêu khía cạnh nên xem lại (đọc lại đề, trường hợp biên, giới hạn dữ liệu, định dạng output). " +
    "KHÔNG nêu tên thuật toán, cấu trúc dữ liệu hay kỹ thuật giải; KHÔNG chỉ ra dòng sai cụ thể.",
  2: "CẤP 2 (cụ thể): tối đa 4 câu. Chỉ ra phần logic trong code có khả năng sai và đặt câu hỏi gợi mở để người học tự sửa. " +
    "KHÔNG nêu tên thuật toán hay kỹ thuật giải đúng.",
  3: "CẤP 3 (chi tiết): mô tả bằng lời các bước của một hướng giải đúng (được nêu tên thuật toán), không viết code hay mã giả.",
};

// Approach names a level-1/2 hint must not reveal.
const APPROACH_TERMS = [
  /quy hoạch động/iu, /\bdynamic programming\b/iu, /\bDP\b/u, /tham lam/iu, /\bgreedy\b/iu,
  /\bBFS\b/u, /\bDFS\b/u, /duyệt (theo )?(chiều rộng|chiều sâu)/iu, /dijkstra/iu, /bellman/iu, /floyd/iu,
  /chia để trị/iu, /divide and conquer/iu, /tìm kiếm nhị phân/iu, /chặt nhị phân/iu, /binary search/iu,
  /segment tree/iu, /cây phân đoạn/iu, /fenwick/iu, /hai con trỏ/iu, /two pointers?/iu, /quay lui/iu, /backtracking/iu,
  /union[- ]find/iu, /\bDSU\b/u, /sàng (nguyên tố|eratosthenes)/iu, /prefix sum/iu, /mảng cộng dồn/iu, /tổng tiền tố/iu,
];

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
        "Không đoán nội dung test ẩn. Viết văn bản thường, không dùng LaTeX hay ký hiệu $...$. " + HINT_LEVELS[level],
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

/** Second guard besides the prompt: reject code, and approach names below level 3. */
export function leakReason(text, level = 3, learnerSource = "") {
  for (const pattern of CODE_PATTERNS) if (pattern.test(text)) return `code pattern ${pattern}`;
  // Inline code that is an expression or statement (`a+b`, `x = 0`), not just a name like `split()`.
  for (const match of text.matchAll(/`([^`\n]+)`/gu)) {
    if (learnerSource && learnerSource.includes(match[1].trim())) continue; // quoting the learner's own code
    if (/[=+\-*/%<>]|\w\s*\(.*\w.*\)/u.test(match[1])) return `inline code ${match[1].slice(0, 40)}`;
  }
  if (level < 3) {
    for (const pattern of APPROACH_TERMS) if (pattern.test(text)) return `approach named at level ${level}: ${pattern}`;
  }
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
    let reason = leakReason(text, level, submission.source);
    if (reason) {
      // One retry with an explicit reminder, then block rather than show code.
      text = await generate([...messages, { role: "assistant", content: text }, {
        role: "user", content: `Câu trả lời trên vi phạm quy tắc (${reason}). Viết lại đúng ${HINT_LEVELS[level]}`,
      }]);
      reason = leakReason(text, level, submission.source);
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
