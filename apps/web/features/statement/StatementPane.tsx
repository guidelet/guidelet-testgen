import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import type { Chat } from "@/shared/api/types";

export function StatementPane({ chat }: { chat: Chat | null }) {
  return (
    <section className="statement-pane">
      <header className="pane-head">
        <div><span className="pane-index">01</span><strong>Statement</strong></div>
        {chat ? <code>{chat.problem_version.problem_id}</code> : null}
      </header>
      <div className="statement-scroll markdown-body">
        {chat ? (
          <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>
            {chat.problem_version.statement}
          </ReactMarkdown>
        ) : <EmptyStatement />}
      </div>
    </section>
  );
}

function EmptyStatement() {
  return <div className="empty-pane"><span>✦</span><p>Nhắn cho AI trong Current Chat.<br />Statement sẽ được dựng ở đây.</p></div>;
}
