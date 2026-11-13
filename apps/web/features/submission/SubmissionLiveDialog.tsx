"use client";

import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import type { Submission } from "@/shared/api/types";
import { HintPanel } from "./HintPanel";

const verdictLabels: Record<string, string> = {
  AC: "Đúng", WA: "Sai đáp án", CE: "Lỗi biên dịch",
  RE: "Lỗi chạy", TLE: "Quá thời gian", MLE: "Quá bộ nhớ", INFRA: "Lỗi hệ thống",
};

export function SubmissionLiveDialog({ open, submission, error, onClose }: {
  open: boolean;
  submission: Submission | null;
  error: string;
  onClose: () => void;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  if (!open || typeof document === "undefined") return null;
  const completed = submission?.status === "completed";
  const results = new Map(submission?.results.map((result) => [result.ordinal, result.verdict]));
  const done = results.size;
  const total = submission?.total_cases || 0;
  const progress = total ? Math.round(done / total * 100) : 0;
  const heading = error && !submission ? "Không nộp được bài" : completed
    ? submission.verdict === "AC" ? "Chấp nhận" : verdictLabels[submission.verdict || ""] || "Đã chấm xong"
    : submission?.status === "queued" ? "Đang chờ máy chấm" : "Đang chấm bài";

  return createPortal(
    <div className="submission-overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="submission-live" role="dialog" aria-modal="true" aria-labelledby="submission-live-title">
        <header className="submission-live-head">
          <div><small>KẾT QUẢ NỘP BÀI</small><h2 id="submission-live-title">{heading}</h2></div>
          <button ref={closeRef} type="button" onClick={onClose} aria-label="Đóng bảng chấm">×</button>
        </header>
        <div className="submission-live-body">
          <div className="submission-live-summary">
            <strong>{done}/{total || "…"} testcase</strong>
            <span>{error && !submission ? "Vui lòng thử lại" : completed ? `${submission.passed_cases}/${total} test đúng` : submission?.status === "running" ? `Đang xử lý test ${Math.min(done + 1, total || 1)}` : "Đang chuẩn bị"}</span>
          </div>
          <div className="submission-live-progress" role="progressbar" aria-label="Tiến độ chấm bài" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${progress}%` }} /></div>
          {total > 0 ? <div className="submission-case-grid">
            {Array.from({ length: total }, (_, index) => {
              const ordinal = index + 1;
              const verdict = results.get(ordinal);
              const active = !completed && submission?.status === "running" && ordinal === done + 1;
              return <div key={ordinal} className={`submission-case ${verdict ? `submission-case--${verdict.toLowerCase()}` : active ? "submission-case--active" : ""}`}>
                <span>Test {String(ordinal).padStart(2, "0")}</span>
                <strong>{verdict || (completed ? "—" : active ? "Đang chạy…" : "Chờ")}</strong>
                {verdict ? <small>{verdictLabels[verdict] || verdict}</small> : null}
              </div>;
            })}
          </div> : !error ? <p className="submission-live-wait">Đang gửi bài và tải danh sách testcase…</p> : null}
          {submission?.error || error ? <p className="submission-live-error" role="alert">{submission?.error || error}</p> : null}
          {completed ? <HintPanel hint={submission.hint} /> : null}
        </div>
        <footer className="submission-live-foot"><span>Test ẩn chỉ hiển thị verdict.</span><button type="button" onClick={onClose}>{completed ? "Đóng" : "Tiếp tục trong nền"}</button></footer>
      </section>
    </div>, document.body,
  );
}
