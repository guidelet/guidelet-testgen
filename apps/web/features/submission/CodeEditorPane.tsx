"use client";

import { useEffect, useState } from "react";
import type { Chat } from "@/shared/api/types";
import type { Submission } from "@/shared/api/types";
import { productApi } from "@/shared/api/client";

const DEFAULT_CODE = `# Viết lời giải Python 3 tại đây\n\ndef solve():\n    pass\n\nif __name__ == "__main__":\n    solve()\n`;

export function CodeEditorPane({ chat }: { chat: Chat | null }) {
  const [source, setSource] = useState(DEFAULT_CODE);
  const [language, setLanguage] = useState<"python3" | "cpp20">("python3");
  const [submission, setSubmission] = useState<Submission | null>(null);
  const [submitError, setSubmitError] = useState("");
  const submitting = submission?.status === "queued" || submission?.status === "running";
  useEffect(() => {
    if (!submission || submission.status === "completed") return;
    const timer = window.setInterval(() => {
      void productApi.getSubmission(submission.id)
        .then(setSubmission)
        .catch((error) => setSubmitError(error instanceof Error ? error.message : "Không đọc được kết quả"));
    }, 700);
    return () => window.clearInterval(timer);
  }, [submission?.id, submission?.status]);

  async function submitCode() {
    if (!chat?.submission_enabled) return;
    setSubmitError("");
    try {
      setSubmission(await productApi.submitCode(chat.id, language, source));
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : "Không submit được code");
    }
  }
  const blocked = chat?.submission_block_reason === "SUITE_NOT_READY"
    ? "Đang đợi testcase được chứng nhận"
    : chat?.submission_block_reason === "TESTCASE_GENERATION_FAILED"
      ? "Sinh testcase thất bại"
      : "Chưa có bài đang mở";
  return (
    <section className="code-pane">
      <header className="pane-head">
        <div><span className="pane-index">02</span><strong>Code</strong></div>
        <select aria-label="Ngôn ngữ" value={language} onChange={(event) => setLanguage(event.target.value as "python3" | "cpp20")}>
          <option value="python3">Python 3</option>
          <option value="cpp20">C++20</option>
        </select>
      </header>
      <textarea aria-label="Source code" spellCheck={false} value={source} onChange={(event) => setSource(event.target.value)} />
      <footer className="submit-bar">
        <div>
          <p>{submission ? `${submission.status}${submission.verdict ? ` · ${submission.verdict} · ${submission.passed_cases}/${submission.total_cases}` : ""}` : (chat?.submission_enabled ? "Test suite đã khóa và sẵn sàng chấm." : blocked)}</p>
          {submitError ? <p className="submit-error">{submitError}</p> : null}
        </div>
        <button type="button" onClick={submitCode} disabled={!chat?.submission_enabled || submitting}>{submitting ? "Judging…" : "Submit"} <span>⌘↵</span></button>
      </footer>
    </section>
  );
}
