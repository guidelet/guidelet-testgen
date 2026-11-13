"use client";

import ReactMarkdown from "react-markdown";
import { HintPanel, hintPending, type SubmissionHint } from "@/features/submission/HintPanel";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { FormEvent, useEffect, useRef, useState } from "react";
import { readJsonResponse } from "@/shared/api/readJsonResponse";

const API = process.env.NEXT_PUBLIC_PLATFORM_API_URL || "";
const terminalStatuses = new Set(["AC", "WA", "CE", "RE", "TLE", "MLE", "OLE", "IE", "CANCELLED"]);

type Testcase = {
  id: string;
  ordinal: number;
  input: string;
  expectedOutput: string;
  visibility: "hidden" | "sample";
  points: number;
};

type Problem = {
  id: string;
  title: string;
  statement: string;
  timeLimitMs: number;
  memoryLimitMb: number;
  checkerType: "token" | "exact";
  allowedLanguages: string[];
  testCount: number;
  totalPoints: number;
  samples?: Testcase[];
};

type TestResult = {
  ordinal: number;
  verdict: string;
  elapsedMs: number;
  memoryKb: number | null;
  pointsAwarded: number;
};

type Submission = {
  id: string;
  problemId: string;
  problemTitle?: string;
  username?: string;
  language: string;
  status: string;
  verdict: string | null;
  score: number;
  maxScore: number;
  compileOutput: string | null;
  createdAt: string;
  tests: TestResult[];
  hint?: SubmissionHint;
};

type User = {
  id: string;
  username: string;
  role: "ADMIN" | "USER";
  active: boolean;
  mustChangePassword: boolean;
  createdAt: string;
  submissionCount?: number;
};

const sourceTemplates = {
  python3: `import sys

def main():
    # Đọc dữ liệu từ stdin và in kết quả ra stdout.
    data = sys.stdin.read().split()

if __name__ == "__main__":
    main()
`,
  cpp20: `#include <bits/stdc++.h>
using namespace std;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    // Đọc dữ liệu từ cin và in kết quả ra cout.
    return 0;
}
`,
  c: `#include <stdio.h>

int main(void) {
    /* Đọc dữ liệu từ stdin và in kết quả ra stdout. */
    return 0;
}
`,
  java: `import java.io.*;
import java.util.*;

public class Main {
    public static void main(String[] args) throws Exception {
        // Đọc dữ liệu từ System.in và in kết quả ra System.out.
    }
}
`,
};
type SourceLanguage = keyof typeof sourceTemplates;
const languageOptions: { id: SourceLanguage; label: string; file: string }[] = [
  { id: "python3", label: "Python 3", file: "main.py" },
  { id: "cpp20", label: "C++20", file: "main.cpp" },
  { id: "c", label: "C", file: "main.c" },
  { id: "java", label: "Java", file: "Main.java" },
];

function verdictClass(verdict?: string | null) {
  if (verdict === "AC") return "verdict verdict--ok";
  if (["QUEUED", "COMPILING", "RUNNING"].includes(verdict || "")) return "verdict verdict--pending";
  return "verdict verdict--bad";
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !(init.body instanceof FormData) && !headers.has("content-type")) {
    headers.set("content-type", "application/json");
  }
  const response = await fetch(`${API}${path}`, { credentials: "include", ...init, headers });
  return readJsonResponse<T>(response, path);
}

function useCurrentUser() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  async function refresh() {
    try {
      const data = await apiRequest<{ user: User | null }>("/api/v1/auth/me");
      setUser(data.user);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    let active = true;
    apiRequest<{ user: User | null }>("/api/v1/auth/me")
      .then((data) => { if (active) setUser(data.user); })
      .catch(() => { if (active) setUser(null); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  return { user, loading, refresh };
}

function useProblems() {
  const [problems, setProblems] = useState<Problem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  async function refresh() {
    try {
      const data = await apiRequest<{ problems: Problem[] }>("/api/v1/problems");
      setProblems(data.problems);
      setError("");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Không kết nối được Platform service");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    let active = true;
    apiRequest<{ problems: Problem[] }>("/api/v1/problems")
      .then((data) => {
        if (!active) return;
        setProblems(data.problems);
        setError("");
      })
      .catch((requestError) => {
        if (!active) return;
        setError(requestError instanceof Error ? requestError.message : "Không kết nối được Platform service");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);
  return { problems, loading, error, refresh };
}

export function HomeDashboard() {
  const { problems, loading, error } = useProblems();
  const [submissions, setSubmissions] = useState<Submission[]>([]);

  useEffect(() => {
    apiRequest<{ submissions: Submission[] }>("/api/v1/submissions?limit=6")
      .then((data) => setSubmissions(data.submissions))
      .catch(() => undefined);
  }, []);

  return (
    <main className="site-main">
      <section className="hero">
        <div>
          <p className="eyebrow"><span>OJ</span> Python 3 · C++20 · C · Java</p>
          <h1>Viết code.<br />Nhận kết quả.</h1>
          <p className="hero-copy">Máy chấm gọn cho bài toán stdin/stdout, có điểm theo testcase và lịch sử chấm rõ ràng.</p>
          <div className="hero-actions">
            <a className="primary-action" href="#problems">Duyệt bài tập</a>
            <a className="text-action" href="/admin/problems">Quản lý đề →</a>
          </div>
        </div>
        <div className="hero-verdict" aria-label="Ví dụ kết quả chấm">
          <span>latest verdict</span><strong>AC</strong><small>100 / 100 điểm</small>
        </div>
      </section>

      <section className="content-section" id="problems">
        <div className="section-heading"><div><p className="eyebrow"><span>01</span> Problem set</p><h2>Bài tập</h2></div><span>{problems.length} bài</span></div>
        {error ? <div className="error-banner">{error}</div> : null}
        {loading ? <p className="muted">Đang tải…</p> : (
          <div className="problem-list">
            {problems.map((problem, index) => (
              <a className="problem-row" href={`/problems/${problem.id}`} key={problem.id}>
                <span>{String(index + 1).padStart(2, "0")}</span>
                <strong>{problem.title}</strong>
                <small>{problem.testCount} test · {problem.totalPoints} điểm · {problem.timeLimitMs} ms</small>
                <b>→</b>
              </a>
            ))}
          </div>
        )}
      </section>

      <section className="content-section history-section">
        <div className="section-heading"><div><p className="eyebrow"><span>02</span> Recent</p><h2>Lịch sử chấm</h2></div><a href="/submissions">Xem tất cả →</a></div>
        <SubmissionTable submissions={submissions} empty="Chưa có lượt chấm nào." />
      </section>
    </main>
  );
}

export function ProblemWorkspace({ problemId }: { problemId: string }) {
  const { user, loading: authLoading } = useCurrentUser();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [language, setLanguage] = useState<SourceLanguage>("python3");
  const [sources, setSources] = useState<Record<SourceLanguage, string>>({ ...sourceTemplates });
  const source = sources[language];
  const [split, setSplit] = useState(45);
  const pageRef = useRef<HTMLElement>(null);
  const [submission, setSubmission] = useState<Submission | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [judgeOpen, setJudgeOpen] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    apiRequest<{ problem: Problem }>(`/api/v1/problems/${problemId}`)
      .then((data) => {
        setProblem(data.problem);
        const firstLanguage = languageOptions.find((option) => data.problem.allowedLanguages.includes(option.id));
        if (firstLanguage) setLanguage(firstLanguage.id);
      })
      .catch((requestError) => setError(requestError instanceof Error ? requestError.message : "Không tải được bài toán"));
  }, [problemId]);

  useEffect(() => {
    if (!submission || (terminalStatuses.has(submission.status) && !hintPending(submission.hint))) return;
    const timer = window.setInterval(async () => {
      try {
        const data = await apiRequest<{ submission: Submission }>(`/api/v1/submissions/${submission.id}`);
        setSubmission(data.submission);
        if (terminalStatuses.has(data.submission.status)) setSubmitting(false);
      } catch (requestError) {
        setError(requestError instanceof Error ? requestError.message : "Không đọc được kết quả");
        setSubmitting(false);
      }
    }, 500);
    return () => window.clearInterval(timer);
  }, [submission]);

  function changeLanguage(next: SourceLanguage) {
    setLanguage(next);
    setSubmission(null);
    setJudgeOpen(false);
  }

  function resizeFromClientX(clientX: number) {
    const bounds = pageRef.current?.getBoundingClientRect();
    if (!bounds) return;
    setSplit(Math.min(70, Math.max(30, ((clientX - bounds.left) / bounds.width) * 100)));
  }

  function startResize(event: React.PointerEvent<HTMLDivElement>) {
    event.currentTarget.setPointerCapture(event.pointerId);
    resizeFromClientX(event.clientX);
  }

  async function submitCode() {
    if (!user) {
      setError("Bạn cần đăng nhập trước khi nộp bài.");
      return;
    }
    setSubmitting(true);
    setSubmission(null);
    setJudgeOpen(true);
    setError("");
    try {
      const data = await apiRequest<{ submission: Submission }>("/api/v1/submissions", {
        method: "POST",
        body: JSON.stringify({ problemId, language, source }),
      });
      setSubmission(data.submission);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Không thể nộp bài");
      setSubmitting(false);
    }
  }

  async function copyLink() {
    await navigator.clipboard.writeText(window.location.href);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }

  if (error && !problem) return <main className="site-main"><div className="error-banner">{error}</div></main>;
  if (!problem) return <main className="site-main"><p className="muted">Đang tải bài toán…</p></main>;

  return (
    <main className="problem-page" ref={pageRef} style={{ "--problem-split": `${split}%` } as React.CSSProperties}>
      {error ? <div className="error-banner">{error}</div> : null}
      <section className="problem-document">
        <div className="problem-kicker"><span>Bài tập</span><button type="button" onClick={copyLink}>{copied ? "Đã sao chép" : "Chia sẻ link"}</button></div>
        <h1>{problem.title}</h1>
        <div className="problem-meta">
          <span>{problem.timeLimitMs} ms</span><span>{problem.memoryLimitMb} MB</span><span>{problem.testCount} test</span><span>{problem.totalPoints} điểm</span>
        </div>
        <article className="markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>{problem.statement}</ReactMarkdown></article>
        {problem.samples?.map((sample) => (
          <div className="sample-card" key={sample.id}>
            <div><small>INPUT #{sample.ordinal}</small><pre>{sample.input}</pre></div>
            <div><small>OUTPUT</small><pre>{sample.expectedOutput}</pre></div>
          </div>
        ))}
      </section>

      <div className="problem-resizer" role="separator" aria-label="Điều chỉnh độ rộng đề bài và khung code" aria-orientation="vertical" aria-valuenow={split} aria-valuemin={30} aria-valuemax={70} tabIndex={0} onPointerDown={startResize} onPointerMove={(event) => { if (event.currentTarget.hasPointerCapture(event.pointerId)) resizeFromClientX(event.clientX); }} onKeyDown={(event) => { if (event.key === "ArrowLeft" || event.key === "ArrowRight") { event.preventDefault(); setSplit((value) => Math.min(70, Math.max(30, value + (event.key === "ArrowRight" ? 2 : -2)))); } }} />

      <section className="code-workspace">
        <div className="workspace-head">
          <p className="eyebrow"><span>CODE</span> Solution</p>
          <div className="language-tabs">
            {languageOptions.filter((option) => problem.allowedLanguages.includes(option.id)).map((option) => <button key={option.id} className={language === option.id ? "active" : ""} onClick={() => changeLanguage(option.id)}>{option.label}</button>)}
          </div>
        </div>
        <div className="editor-wrap">
          <div className="editor-bar"><span>{languageOptions.find((option) => option.id === language)?.file}</span><span>UTF-8 · stdin/stdout</span></div>
          <textarea aria-label="Mã nguồn" spellCheck={false} value={source} onChange={(event) => setSources((current) => ({ ...current, [language]: event.target.value }))} />
        </div>
        <div className="submit-row">
          <p>{user ? `Nộp với tài khoản ${user.username}.` : "Đăng nhập để nộp bài và lưu lịch sử."}</p>
          {user ? <button className="submit-button" disabled={submitting || authLoading} onClick={submitCode}>{submitting ? "Đang chấm…" : "Nộp & chấm"}<span>→</span></button> : <a className="primary-action" href={`/login?returnTo=${encodeURIComponent(`/problems/${problemId}`)}`}>Đăng nhập</a>}
        </div>
        <ResultPanel submission={submission} onOpen={() => setJudgeOpen(true)} />
      </section>
      <JudgeLiveBox
        open={judgeOpen}
        submission={submission}
        problem={problem}
        onClose={() => setJudgeOpen(false)}
      />
    </main>
  );
}

function ResultPanel({ submission, onOpen }: { submission: Submission | null; onOpen: () => void }) {
  return (
    <section className="result-panel" aria-live="polite">
      <div className="result-head">
        <p className="eyebrow"><span>RESULT</span> Verdict</p>
        {submission ? <div className="score-verdict"><strong>{submission.score} / {submission.maxScore}</strong><span className={verdictClass(submission.verdict || submission.status)}>{submission.verdict || submission.status}</span><button className="result-open-button" type="button" onClick={onOpen}>Mở bảng chấm</button></div> : <span className="muted">Chưa có lượt chấm</span>}
      </div>
      {submission?.compileOutput ? <pre className="compile-output">{submission.compileOutput}</pre> : null}
      {submission && terminalStatuses.has(submission.status) ? <HintPanel hint={submission.hint} /> : null}
      {!submission ? <div className="empty-result"><span>⌁</span><p>Kết quả từng testcase sẽ xuất hiện ở bảng chấm trực tiếp.</p></div> : null}
    </section>
  );
}

const statusCopy: Record<string, string> = {
  QUEUED: "Đang xếp hàng",
  COMPILING: "Đang biên dịch",
  RUNNING: "Đang chạy test",
  AC: "Accepted",
  WA: "Wrong Answer",
  CE: "Compile Error",
  RE: "Runtime Error",
  TLE: "Time Limit",
  MLE: "Memory Limit",
  OLE: "Output Limit",
  IE: "Judge Error",
  CANCELLED: "Đã hủy",
};

function JudgeLiveBox({
  open,
  submission,
  problem,
  onClose,
}: {
  open: boolean;
  submission: Submission | null;
  problem: Problem;
  onClose: () => void;
}) {
  const [revealedCount, setRevealedCount] = useState(0);
  const terminal = Boolean(submission && terminalStatuses.has(submission.status));

  useEffect(() => {
    if (!open) return;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [open, onClose]);

  useEffect(() => {
    if (!submission) {
      setRevealedCount(0);
      return;
    }
    if (!terminal) {
      setRevealedCount(submission.tests.length);
      return;
    }
    if (revealedCount >= submission.tests.length) return;
    const revealDelay = Math.max(35, Math.min(140, Math.round(3000 / Math.max(submission.tests.length, 1))));
    const timer = window.setTimeout(
      () => setRevealedCount((count) => Math.min(count + 1, submission.tests.length)),
      revealDelay,
    );
    return () => window.clearTimeout(timer);
  }, [submission, terminal, revealedCount]);

  if (!open) return null;

  const visibleResults = submission?.tests.slice(0, revealedCount) || [];
  const resultByOrdinal = new Map(visibleResults.map((test) => [test.ordinal, test]));
  const sampleOrdinals = new Set((problem.samples || []).map((sample) => sample.ordinal));
  const total = Math.max(problem.testCount, submission?.tests.length || 0, 1);
  const finished = visibleResults.length;
  const revealFinished = terminal && submission ? revealedCount >= submission.tests.length : false;
  const displayedStatus = !submission
    ? "QUEUED"
    : terminal && !revealFinished
      ? "RUNNING"
      : submission.verdict || submission.status;
  const progress = !submission
    ? 4
    : submission.status === "QUEUED"
      ? 9
      : submission.status === "COMPILING"
        ? 22
        : revealFinished
          ? 100
          : Math.max(30, Math.round(24 + (finished / total) * 72));
  const judgingTests = submission?.status === "RUNNING" || (terminal && !revealFinished);

  function stageClass(stage: "queue" | "compile" | "tests") {
    if (!submission) return stage === "queue" ? "is-active" : "";
    if (stage === "queue") return submission.status === "QUEUED" ? "is-active" : "is-done";
    if (stage === "compile") {
      if (submission.status === "QUEUED") return "";
      if (submission.status === "COMPILING") return "is-active";
      return submission.status === "CE" ? "is-failed" : "is-done";
    }
    if (["QUEUED", "COMPILING"].includes(submission.status)) return "";
    if (judgingTests) return "is-active";
    return submission.verdict === "AC" ? "is-done" : "is-failed";
  }

  return (
    <div className="judge-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="judge-live-box" role="dialog" aria-modal="true" aria-labelledby="judge-live-title">
        <header className="judge-live-head">
          <div>
            <p className="judge-live-kicker"><i aria-hidden="true" /> Live judge · {problem.id}</p>
            <h2 id="judge-live-title">{statusCopy[displayedStatus] || displayedStatus}</h2>
            <p>{problem.title}</p>
          </div>
          <div className="judge-live-summary">
            <span className={verdictClass(displayedStatus)}>{displayedStatus}</span>
            <button type="button" onClick={onClose} aria-label="Đóng bảng chấm">×</button>
          </div>
        </header>

        <div className="judge-stages" aria-label="Tiến trình chấm">
          <div className={stageClass("queue")}><span>01</span><strong>Hàng đợi</strong></div>
          <div className={stageClass("compile")}><span>02</span><strong>Biên dịch</strong></div>
          <div className={stageClass("tests")}><span>03</span><strong>Testcases</strong></div>
        </div>

        <div className="judge-progress-row">
          <div>
            <strong>{finished} / {total}</strong>
            <span>test đã có verdict</span>
          </div>
          <b>{progress}%</b>
        </div>
        <div className="judge-progress-track" aria-label={`${progress}% hoàn tất`}>
          <span style={{ width: `${progress}%` }} />
        </div>

        {submission?.compileOutput ? (
          <details className="judge-compile-error" open>
            <summary>Chi tiết lỗi biên dịch</summary>
            <pre>{submission.compileOutput}</pre>
          </details>
        ) : null}

        <div className="judge-test-list" aria-live="polite" aria-label="Verdict theo testcase">
          {Array.from({ length: total }, (_, index) => {
            const ordinal = index + 1;
            const result = resultByOrdinal.get(ordinal);
            const isCurrent = judgingTests && !result && ordinal === finished + 1;
            const kind = sampleOrdinals.has(ordinal) ? "Sample" : "Test ẩn";
            return (
              <article
                className={`judge-test ${result ? (result.verdict === "AC" ? "is-ok" : "is-bad") : isCurrent ? "is-running" : "is-waiting"}`}
                key={ordinal}
              >
                <div className="judge-test-index">{String(ordinal).padStart(2, "0")}</div>
                <div className="judge-test-copy">
                  <strong>{kind} #{String(ordinal).padStart(2, "0")}</strong>
                  <span>{result ? `${result.elapsedMs} ms · +${result.pointsAwarded} điểm` : isCurrent ? "Đang chờ verdict…" : "Chờ chấm"}</span>
                </div>
                <b>{result?.verdict || (isCurrent ? "RUN" : "WAIT")}</b>
              </article>
            );
          })}
        </div>

        <footer className="judge-live-footer">
          <p>{revealFinished && submission ? `Điểm: ${submission.score} / ${submission.maxScore}` : "Không hiển thị input hoặc expected output của test ẩn."}</p>
          <button type="button" onClick={onClose}>{revealFinished ? "Xong" : "Ẩn cửa sổ"}</button>
        </footer>
      </section>
    </div>
  );
}

export function AdminProblems() {
  const { user, loading: authLoading } = useCurrentUser();
  const { problems, loading, error, refresh } = useProblems();
  const [selectedId, setSelectedId] = useState("");
  const [tests, setTests] = useState<Testcase[]>([]);
  const [message, setMessage] = useState("");

  const selected = problems.find((problem) => problem.id === selectedId) || problems[0];

  async function loadTests(id: string) {
    const data = await apiRequest<{ testcases: Testcase[] }>(`/api/v1/problems/${id}/testcases`);
    setTests(data.testcases);
  }

  useEffect(() => {
    if (!selected?.id || user?.role !== "ADMIN") return;
    const timer = window.setTimeout(() => {
      void loadTests(selected.id).catch((requestError) => setMessage(requestError.message));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [selected?.id, user?.role]);

  async function createProblem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const result = await apiRequest<{ problem: Problem }>("/api/v1/problems", {
        method: "POST",
        body: JSON.stringify({
          title: data.get("title"), statement: data.get("statement"),
          timeLimitMs: Number(data.get("timeLimitMs")), memoryLimitMb: Number(data.get("memoryLimitMb")),
          checkerType: data.get("checkerType"),
        }),
      });
      form.reset();
      setSelectedId(result.problem.id);
      setMessage("Đã tạo bài toán. Không cần slug.");
      await refresh();
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "Không thể tạo bài");
    }
  }

  async function saveProblem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    const data = new FormData(event.currentTarget);
    try {
      await apiRequest(`/api/v1/problems/${selected.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: data.get("title"), statement: data.get("statement"),
          timeLimitMs: Number(data.get("timeLimitMs")), memoryLimitMb: Number(data.get("memoryLimitMb")),
          checkerType: data.get("checkerType"),
        }),
      });
      setMessage("Đã lưu thay đổi đề bài.");
      await refresh();
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "Không thể lưu bài");
    }
  }

  async function addTest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      await apiRequest(`/api/v1/problems/${selected.id}/testcases`, {
        method: "POST",
        body: JSON.stringify({
          ordinal: Number(data.get("ordinal")), input: data.get("input"), expectedOutput: data.get("expectedOutput"),
          visibility: data.get("visibility"), points: Number(data.get("points")),
        }),
      });
      form.reset();
      setMessage("Đã thêm testcase.");
      await Promise.all([loadTests(selected.id), refresh()]);
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "Không thể thêm testcase");
    }
  }

  async function importZip(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    const form = event.currentTarget;
    const file = new FormData(form).get("zip");
    if (!(file instanceof File) || !file.size) return setMessage("Hãy chọn file .zip");
    try {
      const response = await fetch(`${API}/api/v1/problems/${selected.id}/testcases/bulk`, {
        method: "POST", headers: { "content-type": "application/zip" }, body: file, credentials: "include",
      });
      const payload = await response.json() as { imported?: number; created?: number; updated?: number; error?: { message?: string } };
      if (!response.ok) throw new Error(payload.error?.message || "Import thất bại");
      form.reset();
      setMessage(`Đã import ${payload.imported} testcase (${payload.created} mới, ${payload.updated} cập nhật).`);
      await Promise.all([loadTests(selected.id), refresh()]);
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "Không thể import ZIP");
    }
  }

  async function patchTest(test: Testcase, patch: Partial<Testcase>) {
    try {
      await apiRequest(`/api/v1/testcases/${test.id}`, { method: "PATCH", body: JSON.stringify(patch) });
      await loadTests(selected.id);
      setMessage(`Đã cập nhật test ${test.ordinal}.`);
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "Không thể cập nhật testcase");
    }
  }

  async function deleteTest(test: Testcase) {
    if (!window.confirm(`Xóa testcase ${test.ordinal}?`)) return;
    await apiRequest(`/api/v1/testcases/${test.id}`, { method: "DELETE" });
    await Promise.all([loadTests(selected.id), refresh()]);
  }

  async function deleteProblem() {
    if (!selected || !window.confirm(`Xóa bài “${selected.title}”?`)) return;
    await apiRequest(`/api/v1/problems/${selected.id}`, { method: "DELETE" });
    setSelectedId("");
    setMessage("Đã xóa bài khỏi danh sách.");
    await refresh();
  }

  if (authLoading) return <main className="admin-page"><p className="muted">Đang kiểm tra quyền truy cập…</p></main>;
  if (!user) return <AuthGate title="Cần đăng nhập" message="Đăng nhập bằng tài khoản admin để quản lý đề." />;
  if (user.role !== "ADMIN") return <AuthGate title="Không đủ quyền" message="Trang này chỉ dành cho ADMIN." />;

  return (
    <main className="admin-page">
      <section className="admin-intro">
        <p className="eyebrow"><span>ADMIN</span> Problem desk</p>
        <h1>Quản lý đề.</h1>
        <p>Tạo, duyệt, sửa hoặc xóa bài. Đề bài dùng Markdown; điểm và visibility nằm trên web, không nằm trong ZIP.</p>
        {error ? <div className="error-banner">{error}</div> : null}
        {message ? <div className="notice">{message}</div> : null}
      </section>

      <section className="admin-columns">
        <form className="admin-card" onSubmit={createProblem}>
          <h2>Tạo bài mới</h2>
          <label>Tiêu đề<input name="title" required /></label>
          <label>Đề bài Markdown<textarea name="statement" required placeholder="# Mô tả&#10;&#10;## Input&#10;..." /></label>
          <div className="form-grid">
            <label>Time limit (ms)<input name="timeLimitMs" type="number" min="50" defaultValue="1000" /></label>
            <label>Memory (MB)<input name="memoryLimitMb" type="number" min="16" defaultValue="256" /></label>
            <label>Checker<select name="checkerType"><option value="token">Token</option><option value="exact">Exact</option></select></label>
          </div>
          <button className="primary-action" type="submit">Tạo bài</button>
        </form>

        <div className="admin-card admin-editor">
          <div className="card-title-row"><h2>Duyệt & chỉnh sửa</h2><span>{loading ? "…" : `${problems.length} bài`}</span></div>
          <label>Chọn bài<select value={selected?.id || ""} onChange={(event) => setSelectedId(event.target.value)}>{problems.map((problem) => <option value={problem.id} key={problem.id}>{problem.title}</option>)}</select></label>
          {selected ? (
            <form key={selected.id} onSubmit={saveProblem}>
              <label>Tiêu đề<input name="title" required defaultValue={selected.title} /></label>
              <label>Đề bài Markdown<textarea name="statement" required defaultValue={selected.statement} /></label>
              <div className="form-grid">
                <label>Time limit<input name="timeLimitMs" type="number" defaultValue={selected.timeLimitMs} /></label>
                <label>Memory<input name="memoryLimitMb" type="number" defaultValue={selected.memoryLimitMb} /></label>
                <label>Checker<select name="checkerType" defaultValue={selected.checkerType}><option value="token">Token</option><option value="exact">Exact</option></select></label>
              </div>
              <div className="admin-actions"><button className="primary-action">Lưu thay đổi</button><a href={`/problems/${selected.id}`}>Xem trang bài</a><button className="danger-action" type="button" onClick={deleteProblem}>Xóa bài</button></div>
            </form>
          ) : <p className="muted">Chưa có bài toán.</p>}
        </div>
      </section>

      {selected ? (
        <section className="testcase-admin">
          <div className="testcase-tools">
            <form className="admin-card" onSubmit={importZip}>
              <h2>Import ZIP</h2>
              <p className="muted">Chỉ cần các cặp <code>01.in</code> + <code>01.out</code>, <code>02.in</code> + <code>02.out</code>… Không có manifest.</p>
              <input name="zip" type="file" accept=".zip,application/zip" required />
              <button className="primary-action">Import testcase</button>
            </form>
            <form className="admin-card" onSubmit={addTest}>
              <h2>Thêm thủ công</h2>
              <div className="form-grid"><label>Số test<input name="ordinal" type="number" min="1" required /></label><label>Điểm<input name="points" type="number" min="0" defaultValue="1" /></label><label>Visibility<select name="visibility"><option value="hidden">Ẩn</option><option value="sample">Hiện mẫu</option></select></label></div>
              <label>Input<textarea name="input" /></label><label>Expected output<textarea name="expectedOutput" /></label>
              <button className="primary-action">Thêm testcase</button>
            </form>
          </div>
          <div className="testcase-list">
            <div className="section-heading"><div><p className="eyebrow"><span>TESTS</span> Web settings</p><h2>Testcase</h2></div><strong>{tests.reduce((sum, test) => sum + test.points, 0)} điểm</strong></div>
            {tests.map((test) => (
              <article className="testcase-row" key={test.id}>
                <strong>{String(test.ordinal).padStart(2, "0")}</strong>
                <select value={test.visibility} onChange={(event) => patchTest(test, { visibility: event.target.value as Testcase["visibility"] })}><option value="hidden">Ẩn</option><option value="sample">Hiện mẫu</option></select>
                <label>Điểm<input type="number" min="0" value={test.points} onChange={(event) => setTests((current) => current.map((item) => item.id === test.id ? { ...item, points: Number(event.target.value) } : item))} onBlur={(event) => patchTest(test, { points: Number(event.target.value) })} /></label>
                <small>{test.input.length}B input · {test.expectedOutput.length}B output</small>
                <button className="danger-action" type="button" onClick={() => deleteTest(test)}>Xóa</button>
              </article>
            ))}
          </div>
        </section>
      ) : null}
    </main>
  );
}

export function SubmissionsPage({ queueOnly = false }: { queueOnly?: boolean }) {
  const { user, loading: authLoading } = useCurrentUser();
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!user) return;
    let active = true;
    async function load() {
      try {
        const data = await apiRequest<{ submissions: Submission[] }>(queueOnly ? "/api/v1/queue" : "/api/v1/submissions?limit=100");
        if (active) setSubmissions(data.submissions);
      } catch (requestError) {
        if (active) setError(requestError instanceof Error ? requestError.message : "Không tải được dữ liệu");
      }
    }
    void load();
    const timer = queueOnly ? window.setInterval(load, 1000) : undefined;
    return () => { active = false; if (timer) window.clearInterval(timer); };
  }, [queueOnly, user]);
  if (authLoading) return <main className="site-main"><p className="muted">Đang tải tài khoản…</p></main>;
  if (!user) return <AuthGate title="Lịch sử riêng của bạn" message="Đăng nhập để xem hàng chờ và các bài bạn đã nộp." />;
  return <main className="site-main content-section"><div className="section-heading"><div><p className="eyebrow"><span>{queueOnly ? "LIVE" : "LOG"}</span> Judge</p><h1>{queueOnly ? "Hàng chờ" : "Lịch sử chấm"}</h1></div><span>{user.role === "ADMIN" ? "Toàn hệ thống" : user.username} · {submissions.length} lượt</span></div>{error ? <div className="error-banner">{error}</div> : null}<SubmissionTable submissions={submissions} empty={queueOnly ? "Hàng chờ đang trống." : "Chưa có lượt chấm."} /></main>;
}

function SubmissionTable({ submissions, empty }: { submissions: Submission[]; empty: string }) {
  if (!submissions.length) return <div className="empty-result"><span>⌁</span><p>{empty}</p></div>;
  return <div className="submission-table">{submissions.map((submission) => <div className="submission-row" key={submission.id}><a href={`/submissions/${submission.id}`}>{submission.problemTitle || submission.problemId}<small>#{submission.id.slice(-6)}</small></a><span>{submission.username ? `${submission.username} · ` : ""}{languageOptions.find((option) => option.id === submission.language)?.label || submission.language}</span><strong>{submission.score} / {submission.maxScore}</strong><b className={verdictClass(submission.verdict || submission.status)}>{submission.verdict || submission.status}</b><time>{new Date(submission.createdAt).toLocaleString("vi-VN")}</time></div>)}</div>;
}

function AuthGate({ title, message }: { title: string; message: string }) {
  return <main className="auth-gate"><div className="auth-card"><p className="eyebrow"><span>AUTH</span> KtoxzJudge</p><h1>{title}</h1><p>{message}</p><a className="primary-action" href="/login">Đăng nhập</a></div></main>;
}

export function LoginPage() {
  const { user, loading } = useCurrentUser();
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!loading && user) window.location.replace("/account");
  }, [loading, user]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    const data = new FormData(event.currentTarget);
    try {
      await apiRequest("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ username: data.get("username"), password: data.get("password") }),
      });
      const target = new URLSearchParams(window.location.search).get("returnTo");
      window.location.replace(target?.startsWith("/") && !target.startsWith("//") ? target : "/");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Không thể đăng nhập");
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <form className="auth-card" onSubmit={login}>
        <p className="eyebrow"><span>AUTH</span> KtoxzJudge</p>
        <h1>Đăng nhập.</h1>
        <p>Lịch sử nộp bài và quyền quản trị được lưu theo tài khoản.</p>
        {error ? <div className="error-banner">{error}</div> : null}
        <label>Username<input name="username" autoComplete="username" required /></label>
        <label>Mật khẩu<input name="password" type="password" autoComplete="current-password" required /></label>
        <button className="primary-action" disabled={submitting}>{submitting ? "Đang đăng nhập…" : "Đăng nhập"}</button>
      </form>
    </main>
  );
}

export function AccountPage() {
  const { user, loading, refresh } = useCurrentUser();
  const [users, setUsers] = useState<User[]>([]);
  const [message, setMessage] = useState("");

  async function loadUsers() {
    const data = await apiRequest<{ users: User[] }>("/api/v1/users");
    setUsers(data.users);
  }

  useEffect(() => {
    if (user?.role !== "ADMIN") return;
    apiRequest<{ users: User[] }>("/api/v1/users")
      .then((data) => setUsers(data.users))
      .catch((requestError) => setMessage(requestError instanceof Error ? requestError.message : "Không tải được danh sách user"));
  }, [user?.role]);

  async function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    if (data.get("newPassword") !== data.get("confirmPassword")) return setMessage("Mật khẩu xác nhận không khớp.");
    try {
      await apiRequest("/api/v1/auth/password", {
        method: "PATCH",
        body: JSON.stringify({ currentPassword: data.get("currentPassword"), newPassword: data.get("newPassword") }),
      });
      form.reset();
      setMessage("Đã đổi mật khẩu.");
      await refresh();
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "Không thể đổi mật khẩu");
    }
  }

  async function createUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      await apiRequest("/api/v1/users", { method: "POST", body: JSON.stringify({ username: data.get("username"), password: data.get("password"), role: data.get("role") }) });
      form.reset();
      setMessage("Đã tạo tài khoản. User sẽ được yêu cầu đổi mật khẩu sau lần đăng nhập đầu tiên.");
      await loadUsers();
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "Không thể tạo tài khoản");
    }
  }

  async function updateUser(target: User, patch: Partial<User> & { password?: string }) {
    try {
      await apiRequest(`/api/v1/users/${target.id}`, { method: "PATCH", body: JSON.stringify(patch) });
      setMessage(`Đã cập nhật ${target.username}.`);
      await loadUsers();
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "Không thể cập nhật tài khoản");
    }
  }

  async function resetUserPassword(target: User) {
    const password = window.prompt(`Mật khẩu tạm mới cho ${target.username} (ít nhất 8 ký tự):`);
    if (!password) return;
    await updateUser(target, { password });
  }

  if (loading) return <main className="site-main"><p className="muted">Đang tải tài khoản…</p></main>;
  if (!user) return <AuthGate title="Cần đăng nhập" message="Đăng nhập để quản lý tài khoản của bạn." />;

  return (
    <main className="account-page">
      <section className="account-heading">
        <p className="eyebrow"><span>{user.role}</span> Account</p><h1>{user.username}</h1>
        <p>Vai trò: <strong>{user.role}</strong></p>
        {user.mustChangePassword ? <div className="password-warning">Bạn đang dùng mật khẩu tạm. Hãy đổi mật khẩu ngay.</div> : null}
        {message ? <div className="notice">{message}</div> : null}
      </section>
      <section className="account-grid">
        <form className="admin-card" onSubmit={changePassword}>
          <h2>Đổi mật khẩu</h2>
          <label>Mật khẩu hiện tại<input name="currentPassword" type="password" required autoComplete="current-password" /></label>
          <label>Mật khẩu mới<input name="newPassword" type="password" minLength={8} maxLength={128} required autoComplete="new-password" /></label>
          <label>Xác nhận mật khẩu<input name="confirmPassword" type="password" minLength={8} maxLength={128} required autoComplete="new-password" /></label>
          <button className="primary-action">Đổi mật khẩu</button>
        </form>
        {user.role === "ADMIN" ? (
          <form className="admin-card" onSubmit={createUser}>
            <h2>Tạo tài khoản</h2>
            <label>Username<input name="username" required pattern="[a-zA-Z0-9_.-]{3,32}" /></label>
            <label>Mật khẩu tạm<input name="password" type="password" minLength={8} maxLength={128} required /></label>
            <label>Role<select name="role"><option value="USER">USER</option><option value="ADMIN">ADMIN</option></select></label>
            <button className="primary-action">Tạo user</button>
          </form>
        ) : null}
      </section>
      {user.role === "ADMIN" ? (
        <section className="user-admin">
          <div className="section-heading"><div><p className="eyebrow"><span>RBAC</span> Users</p><h2>Tài khoản</h2></div><span>{users.length} user</span></div>
          {users.map((target) => (
            <article className="user-row" key={target.id}>
              <div><strong>{target.username}</strong><small>{target.submissionCount || 0} bài đã nộp{target.mustChangePassword ? " · mật khẩu tạm" : ""}</small></div>
              <select value={target.role} disabled={target.id === user.id} onChange={(event) => updateUser(target, { role: event.target.value as User["role"] })}><option value="USER">USER</option><option value="ADMIN">ADMIN</option></select>
              <button type="button" className={target.active ? "status-action active" : "status-action"} disabled={target.id === user.id} onClick={() => updateUser(target, { active: !target.active })}>{target.active ? "Đang hoạt động" : "Đã khóa"}</button>
              <button type="button" className="text-action" onClick={() => resetUserPassword(target)}>Đặt lại mật khẩu</button>
            </article>
          ))}
        </section>
      ) : null}
    </main>
  );
}
