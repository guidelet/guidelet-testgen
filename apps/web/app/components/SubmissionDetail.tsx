"use client";

import { useEffect, useState } from "react";

const API = process.env.NEXT_PUBLIC_PLATFORM_API_URL || "";
const terminal = new Set(["AC", "WA", "CE", "RE", "TLE", "MLE", "OLE", "IE", "CANCELLED"]);

type TestResult = { ordinal: number; verdict: string; elapsedMs: number; memoryKb: number | null; pointsAwarded: number };
type Submission = {
  id: string; problemId: string; problemTitle?: string; userId: string; username?: string;
  language: string; source: string; status: string; verdict: string | null; compileOutput: string | null;
  score: number; maxScore: number; createdAt: string; startedAt: string | null; completedAt: string | null; tests: TestResult[];
};

function verdictClass(verdict?: string | null) {
  if (verdict === "AC") return "verdict verdict--ok";
  if (["QUEUED", "COMPILING", "RUNNING"].includes(verdict || "")) return "verdict verdict--pending";
  return "verdict verdict--bad";
}

async function loadSubmission(id: string) {
  const response = await fetch(`${API}/api/v1/submissions/${id}`, { credentials: "include" });
  const payload = await response.json() as { submission?: Submission; error?: { code?: string; message?: string } };
  if (!response.ok) throw Object.assign(new Error(payload.error?.message || "Không tải được submission"), { code: payload.error?.code });
  return payload.submission as Submission;
}

export function SubmissionDetail({ submissionId }: { submissionId: string }) {
  const [submission, setSubmission] = useState<Submission | null>(null);
  const [error, setError] = useState("");
  const [authRequired, setAuthRequired] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    async function refresh() {
      try {
        const data = await loadSubmission(submissionId);
        if (!active) return;
        setSubmission(data);
        if (!terminal.has(data.status)) timer = window.setTimeout(refresh, 700);
      } catch (requestError) {
        if (!active) return;
        setError(requestError instanceof Error ? requestError.message : "Không tải được submission");
        setAuthRequired((requestError as { code?: string }).code === "AUTH_REQUIRED");
      }
    }
    void refresh();
    return () => { active = false; if (timer) window.clearTimeout(timer); };
  }, [submissionId]);

  if (authRequired) return <main className="auth-gate"><div className="auth-card"><h1>Cần đăng nhập.</h1><p>Đăng nhập để xem lại code và kết quả của lần nộp này.</p><a className="primary-action" href={`/login?returnTo=${encodeURIComponent(`/submissions/${submissionId}`)}`}>Đăng nhập</a></div></main>;
  if (error) return <main className="site-main"><div className="error-banner">{error}</div><a className="text-action" href="/submissions">← Quay lại lịch sử</a></main>;
  if (!submission) return <main className="site-main"><p className="muted">Đang tải lần nộp…</p></main>;

  const languageDetails: Record<string, { label: string; file: string }> = {
    python3: { label: "Python 3", file: "main.py" },
    cpp20: { label: "C++20", file: "main.cpp" },
    c: { label: "C", file: "main.c" },
    java: { label: "Java", file: "Main.java" },
  };
  const languageLabel = languageDetails[submission.language]?.label || submission.language;
  const sourceFile = languageDetails[submission.language]?.file || "source";
  return (
    <main className="submission-detail-page">
      <aside className="submission-summary">
        <a className="back-link" href="/submissions">← Lịch sử</a>
        <p className="eyebrow"><span>SUB</span> {submission.id.slice(-8)}</p>
        <h1>{submission.problemTitle || "Lần nộp"}</h1>
        <div className="submission-main-verdict"><strong className={verdictClass(submission.verdict || submission.status)}>{submission.verdict || submission.status}</strong><b>{submission.score} / {submission.maxScore}</b><small>điểm</small></div>
        <dl className="submission-meta-list">
          <div><dt>Tài khoản</dt><dd>{submission.username || "—"}</dd></div>
          <div><dt>Ngôn ngữ</dt><dd>{languageLabel}</dd></div>
          <div><dt>Nộp lúc</dt><dd>{new Date(submission.createdAt).toLocaleString("vi-VN")}</dd></div>
          <div><dt>Hoàn thành</dt><dd>{submission.completedAt ? new Date(submission.completedAt).toLocaleString("vi-VN") : "Đang xử lý"}</dd></div>
        </dl>
        <a className="secondary-action problem-detail-link" href={`/problems/${submission.problemId}`}>Mở đề bài ↗</a>
      </aside>
      <section className="submission-detail-content">
        <div className="submission-code-head"><div><span>SOURCE</span><strong>{sourceFile}</strong></div><small>Đã lưu cùng lần nộp · chỉ đọc</small></div>
        <pre className="saved-source"><code>{submission.source}</code></pre>
        {submission.compileOutput ? <section className="submission-compile"><h2>Compiler output</h2><pre>{submission.compileOutput}</pre></section> : null}
        <section className="submission-tests-detail">
          <div className="section-heading"><div><p className="eyebrow"><span>RESULTS</span> Testcases</p><h2>Kết quả chấm</h2></div><strong>{submission.tests.length} test</strong></div>
          <div className="submission-test-table">
            <div className="submission-test-head"><span>Test</span><span>Verdict</span><span>Thời gian</span><span>Điểm</span></div>
            {submission.tests.map((test) => <div className="submission-test-line" key={test.ordinal}><strong>{String(test.ordinal).padStart(2, "0")}</strong><span className={verdictClass(test.verdict)}>{test.verdict}</span><span>{test.elapsedMs} ms</span><b>+{test.pointsAwarded}</b></div>)}
          </div>
          {!submission.tests.length ? <div className="empty-result"><span>•••</span><p>Máy chấm đang xử lý testcase.</p></div> : null}
        </section>
      </section>
    </main>
  );
}
