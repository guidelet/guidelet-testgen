"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { hintPending } from "./HintPanel";
import type { Chat } from "@/shared/api/types";
import type { Submission, SubmissionLanguage } from "@/shared/api/types";
import { productApi } from "@/shared/api/client";
import { setEditorDraft } from "@/shared/editorDraft";
import { SubmissionLiveDialog } from "./SubmissionLiveDialog";

const templates: Record<SubmissionLanguage, string> = {
  python3: `# Viết lời giải Python 3 tại đây\n\ndef solve():\n    pass\n\nif __name__ == "__main__":\n    solve()\n`,
  cpp20: `#include <bits/stdc++.h>\nusing namespace std;\n\nint main() {\n    ios::sync_with_stdio(false);\n    cin.tie(nullptr);\n    // Viết lời giải tại đây.\n    return 0;\n}\n`,
  c: `#include <stdio.h>\n\nint main(void) {\n    /* Viết lời giải tại đây. */\n    return 0;\n}\n`,
  java: `import java.io.*;\nimport java.util.*;\n\npublic class Main {\n    public static void main(String[] args) throws Exception {\n        // Viết lời giải tại đây.\n    }\n}\n`,
};
const languages: { id: SubmissionLanguage; label: string }[] = [
  { id: "python3", label: "Python 3" },
  { id: "cpp20", label: "C++20" },
  { id: "c", label: "C" },
  { id: "java", label: "Java" },
];

export function CodeEditorPane({ chat }: { chat: Chat | null }) {
  const [drafts, setDrafts] = useState<Record<string, Record<SubmissionLanguage, string>>>({});
  const [language, setLanguage] = useState<SubmissionLanguage>("python3");
  const draftKey = chat?.id || "new-chat";
  const currentChatId = useRef(chat?.id);
  currentChatId.current = chat?.id;
  const source = (drafts[draftKey] || templates)[language];
  const [submission, setSubmission] = useState<Submission | null>(null);
  const [submitError, setSubmitError] = useState("");
  const [requesting, setRequesting] = useState(false);
  const [resultOpen, setResultOpen] = useState(false);
  const closeResult = useCallback(() => setResultOpen(false), []);
  useEffect(() => {
    // The untouched template is not the learner's code, so the tutor gets nothing.
    setEditorDraft(chat?.id && source !== templates[language] ? { chatId: chat.id, language, source } : null);
  }, [chat?.id, language, source]);
  useEffect(() => () => setEditorDraft(null), []);
  const submitting = requesting || submission?.status === "queued" || submission?.status === "running";
  useEffect(() => {
    setSubmission(null);
    setSubmitError("");
    setResultOpen(false);
    setRequesting(false);
  }, [chat?.id]);
  useEffect(() => {
    if (!submission || (submission.status === "completed" && !hintPending(submission.hint))) return;
    const timer = window.setInterval(() => {
      void productApi.getSubmission(submission.id, submission.chat_id)
        .then(setSubmission)
        .catch((error) => setSubmitError(error instanceof Error ? error.message : "Không đọc được kết quả"));
    }, 700);
    return () => window.clearInterval(timer);
  }, [submission?.id, submission?.status, submission?.hint?.status]);

  async function submitCode() {
    if (!chat?.submission_enabled || submitting) return;
    setSubmitError("");
    setSubmission(null);
    setRequesting(true);
    setResultOpen(true);
    const chatId = chat.id;
    try {
      const created = await productApi.submitCode(chatId, language, source);
      if (currentChatId.current === chatId) setSubmission(created);
    } catch (error) {
      if (currentChatId.current === chatId) setSubmitError(error instanceof Error ? error.message : "Không submit được code");
    } finally {
      if (currentChatId.current === chatId) setRequesting(false);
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
        <select aria-label="Ngôn ngữ" value={language} onChange={(event) => setLanguage(event.target.value as SubmissionLanguage)}>
          {languages.map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </header>
      <textarea aria-label="Source code" spellCheck={false} value={source} onChange={(event) => setDrafts((current) => ({ ...current, [draftKey]: { ...(current[draftKey] || templates), [language]: event.target.value } }))} onKeyDown={(event) => { if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && chat?.submission_enabled && !submitting) { event.preventDefault(); void submitCode(); } }} />
      <footer className="submit-bar">
        <div>
          <p>{submission ? (submission.status === "completed" ? `Đã chấm · ${submission.verdict || "—"} · ${submission.passed_cases}/${submission.total_cases} test đúng` : `Đang chấm · ${submission.results.length}/${submission.total_cases} test`) : (chat?.submission_enabled ? "Test suite đã khóa và sẵn sàng chấm." : blocked)}</p>
          {submitError ? <p className="submit-error">{submitError}</p> : null}
          {submission ? <button className="submission-reopen" type="button" onClick={() => setResultOpen(true)}>Xem bảng chấm</button> : null}
        </div>
        <button type="button" onClick={submitCode} disabled={!chat?.submission_enabled || submitting}>{submitting ? "Đang chấm…" : "Nộp bài"} <span>Ctrl/⌘ Enter</span></button>
      </footer>
      <SubmissionLiveDialog open={resultOpen} submission={submission} error={submitError} onClose={closeResult} />
    </section>
  );
}
