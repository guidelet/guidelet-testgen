import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import type { Chat } from "@/shared/api/types";
import { useEffect, useState } from "react";

export function StatementPane({ chat, onRevise }: { chat: Chat | null; onRevise: (statement: string) => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { setEditing(false); setDraft(chat?.problem_version.statement || ""); }, [chat?.problem_version.id]);
  async function save() {
    setError("");
    try { await onRevise(draft); setEditing(false); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Không lưu được đề"); }
  }
  return (
    <section className="statement-pane">
      <header className="pane-head">
        <div><span className="pane-index">01</span><strong>Đề bài</strong></div>
        {chat ? <div><code title={chat.problem_version.problem_id}>#{chat.problem_version.problem_id.slice(-8)}</code><button type="button" disabled={Boolean(chat.deleted_at)} onClick={() => setEditing(!editing)}>{editing ? "Hủy" : "Sửa đề"}</button></div> : null}
      </header>
      <div className="statement-scroll markdown-body">
        {chat && editing ? <div className="statement-editor">
          <p>Sửa đề sẽ tạo phiên bản mới. Testcase hiện tại cần được sinh lại cho phiên bản mới.</p>
          <textarea value={draft} onChange={(event) => setDraft(event.target.value)} aria-label="Nội dung đề bài" />
          <button type="button" onClick={() => void save()}>Lưu phiên bản mới</button>
          {error ? <p className="form-error">{error}</p> : null}
        </div> : chat ? (
          <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>
            {chat.problem_version.statement}
          </ReactMarkdown>
        ) : <EmptyStatement />}
      </div>
    </section>
  );
}

function EmptyStatement() {
  return <div className="empty-pane"><span>✦</span><p>Nhắn cho AI trong cuộc trò chuyện.<br />Đề bài sẽ xuất hiện ở đây.</p></div>;
}
