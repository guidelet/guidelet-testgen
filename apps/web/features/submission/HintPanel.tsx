"use client";

import ReactMarkdown from "react-markdown";

export type SubmissionHint = { status: string; level: number | null; text: string | null } | null | undefined;

const HINT_LEVEL_LABELS: Record<number, string> = { 1: "Gợi ý hướng", 2: "Gợi ý cụ thể", 3: "Gợi ý chi tiết" };

export function hintPending(hint: SubmissionHint): boolean {
  return hint?.status === "PENDING" || hint?.status === "RUNNING";
}

/** Hint shown after judging; never contains code (filtered server-side). */
export function HintPanel({ hint }: { hint: SubmissionHint }) {
  if (!hint || hint.status === "DISABLED") return null;
  if (hintPending(hint)) {
    return <aside className="hint-panel hint-panel--pending" aria-live="polite">Đang soạn gợi ý cho bài nộp này…</aside>;
  }
  if (hint.status !== "DONE" || !hint.text) {
    return <aside className="hint-panel hint-panel--muted">Chưa tạo được gợi ý cho lần nộp này.</aside>;
  }
  return (
    <aside className="hint-panel" aria-live="polite">
      <small>{HINT_LEVEL_LABELS[hint.level ?? 1] || "Gợi ý"}</small>
      {/* Markdown without raw HTML; images and links are rendered as plain text. */}
      <div className="hint-panel-body">
        <ReactMarkdown skipHtml disallowedElements={["img", "a"]} unwrapDisallowed>{hint.text}</ReactMarkdown>
      </div>
    </aside>
  );
}
