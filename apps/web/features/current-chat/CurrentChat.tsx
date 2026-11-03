import type { Chat, GenerationJob, ProgressEvent } from "@/shared/api/types";
import { GenerationProgress } from "@/features/generation-progress/GenerationProgress";
import { ChatComposer } from "./ChatComposer";
import { productApi } from "@/shared/api/client";
import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";

const CHAT_STATUS: Record<string, string> = {
  statement_ready: "Đã có đề", generation_queued: "Đang chờ", generating: "Đang sinh test",
  certifying: "Đang chứng nhận", ready: "Sẵn sàng", degraded_ready: "Sẵn sàng một phần",
  failed: "Thất bại", canceled: "Đã hủy",
};

export function CurrentChat({
  chat,
  job,
  events,
  connection,
  onStarted,
  onUpdated,
  onNew,
}: {
  chat: Chat | null;
  job: GenerationJob | null;
  events: ProgressEvent[];
  connection: string;
  onStarted: (chat: Chat) => void;
  onUpdated: (chat: Chat) => void;
  onNew: () => void;
}) {
  const visible = events.slice(-5);
  const generating = Boolean(chat?.generation_job_id) && (
    job ? job.status === "queued" || job.status === "running" :
      chat?.status === "generation_queued" || chat?.status === "generating"
  );
  const [generationError, setGenerationError] = useState("");
  const [starting, setStarting] = useState(false);
  const [streamed, setStreamed] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const followBottom = useRef(true);
  useEffect(() => { setStreamed(null); followBottom.current = true; }, [chat?.id]);
  useEffect(() => {
    const panel = scrollRef.current;
    if (panel && followBottom.current) panel.scrollTop = panel.scrollHeight;
  }, [chat?.id, chat?.messages?.length, streamed]);
  async function generate() {
    if (!chat || starting) return;
    setStarting(true);
    setGenerationError("");
    try {
      await productApi.startGeneration(chat.id);
      onUpdated(await productApi.getChat(chat.id));
    } catch (error) {
      setGenerationError(error instanceof Error ? error.message : "Không thể sinh testcase");
    } finally {
      setStarting(false);
    }
  }
  return (
    <main className="current-chat">
      <header className="chat-head">
        <div><small>BÀI ĐANG MỞ</small><h1>{chat?.title || "Bắt đầu với một đề bài"}</h1></div>
        {chat ? <span className={`quality-badge quality-badge--${chat.status}`}>{CHAT_STATUS[chat.status] || chat.status}</span> : null}
      </header>
      {generating ? <div className="pinned-generation" role="status" aria-label="Tiến độ sinh testcase">
        {job ? <GenerationProgress job={job} events={events} connection={connection} /> :
          <div className="progress-empty">Đang tải tiến độ sinh testcase…</div>}
      </div> : null}
      <div className="chat-scroll" ref={scrollRef} onScroll={(event) => {
        const panel = event.currentTarget;
        followBottom.current = panel.scrollHeight - panel.scrollTop - panel.clientHeight < 100;
      }}>
        {chat ? (
          <>
            {(chat.messages || []).map((message) => (
              <article key={message.id} className={`chat-message ${message.role === "assistant" ? "harness-message" : "user-message"}`}>
                <span>{message.role === "assistant" ? "AI" : "YOU"}</span>
                <div className={message.role === "assistant" ? "chat-markdown" : "chat-plain"}>
                  {message.role === "assistant" ? (
                    <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>{message.content}</ReactMarkdown>
                  ) : <p>{message.content}</p>}
                </div>
              </article>
            ))}
            {streamed !== null ? <article className="chat-message harness-message streaming-message" aria-live="polite">
              <span>AI</span>
              <div className="chat-markdown">
                {streamed ? <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>{streamed}</ReactMarkdown> : <p>Đang trả lời<span className="stream-cursor">▍</span></p>}
              </div>
            </article> : null}
            <article className="artifact-message">
              <span>ĐỀ BÀI</span>
              <strong title={chat.problem_version.problem_id}>#{chat.problem_version.problem_id.slice(-8)}</strong>
              <small>Phiên bản {chat.problem_version.id.slice(-8)} · xem ở khung bên phải</small>
            </article>
            {!generating ? <GenerationProgress job={job} events={events} connection={connection} /> : null}
            <button className="primary-button" type="button" onClick={() => void generate()} disabled={Boolean(chat.deleted_at) || starting || job?.status === "queued" || job?.status === "running"}>
              {starting ? "Đang gửi…" : chat.active_suite_id ? "Sinh lại testcase" : "Sinh testcase"}
            </button>
            {generationError ? <p className="form-error">{generationError}</p> : null}
            {visible.length ? <ol className="event-timeline">{visible.map((event) => (
              <li key={event.sequence}><span>{String(event.sequence).padStart(2, "0")}</span><div><strong>{event.message}</strong><small>{event.stage}</small></div><time>{event.percent}%</time></li>
            ))}</ol> : null}
          </>
        ) : (
          <section className="chat-welcome">
            <span className="welcome-glyph">⌁</span>
            <h2>Một đề bài.<br />Một harness có bằng chứng.</h2>
            <p>Mô tả bài muốn tạo hoặc chọn một bài tập có sẵn. Bạn có thể sinh testcase khi đã sẵn sàng.</p>
          </section>
        )}
      </div>
      <div className="chat-composer">
        <ChatComposer chat={chat} onStarted={onStarted} onUpdated={onUpdated} onStream={setStreamed} onNew={onNew} />
      </div>
    </main>
  );
}
