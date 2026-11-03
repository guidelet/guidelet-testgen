import type { GenerationJob, ProgressEvent } from "@/shared/api/types";

const STAGE_LABELS: Record<string, string> = {
  queued: "Đang xếp hàng",
  pipeline_startup: "Khởi động pipeline",
  "generation.output_checker": "Sinh output checker",
  "generation.test_model": "Phân tích mô hình test",
  "generation.solutions": "Sinh lời giải tham chiếu",
  "judge.compile_pool": "Biên dịch ứng viên",
  "certification.mutants": "Chứng nhận mutant",
  "generation.testcases": "Sinh testcase",
  "generation.testcase_repair": "Sửa testcase",
  "certification.survivor_audit": "Audit lỗi còn sống",
  "oracle.fetch.total": "Đối chiếu oracle",
  "pipeline.total": "Hoàn tất pipeline",
  succeeded: "Đã sinh xong",
  failed: "Sinh testcase thất bại",
  canceled: "Đã hủy",
};

export function GenerationProgress({
  job,
  events,
  connection,
}: {
  job: GenerationJob | null;
  events: ProgressEvent[];
  connection: string;
}) {
  if (!job) return <div className="progress-empty">Chưa có job sinh testcase.</div>;
  const latest = events.at(-1);
  const stage = STAGE_LABELS[latest?.stage || job.stage] || latest?.message || job.stage;
  return (
    <section className={`generation-card generation-card--${job.status}`} aria-live="polite">
      <div className="generation-head">
        <div><span className="status-dot" /> <strong>{stage}</strong></div>
        <span>{job.percent}%</span>
      </div>
      <div className="progress-track" role="progressbar" aria-valuenow={job.percent} aria-valuemin={0} aria-valuemax={100}>
        <span style={{ width: `${job.percent}%` }} />
      </div>
      <div className="generation-meta">
        <span>{job.completed_units}/{job.total_units} bài</span>
        <span>{["succeeded", "failed", "canceled"].includes(job.status) ? "Đã kết thúc" : connection === "live" ? "Cập nhật trực tiếp" : "Đang kết nối…"}</span>
      </div>
      {job.error ? <p className="generation-error">{job.error}</p> : null}
    </section>
  );
}
