import type { Chat, GenerationJob, ProgressEvent } from "@/shared/api/types";
import { GenerationProgress } from "@/features/generation-progress/GenerationProgress";
import { ChatComposer } from "./ChatComposer";

export function CurrentChat({
  chat,
  job,
  events,
  connection,
  onStarted,
  onNew,
}: {
  chat: Chat | null;
  job: GenerationJob | null;
  events: ProgressEvent[];
  connection: string;
  onStarted: (chat: Chat) => void;
  onNew: () => void;
}) {
  const visible = events.slice(-5);
  return (
    <main className="current-chat">
      <header className="chat-head">
        <div><small>CURRENT CHAT</small><h1>{chat?.title || "Bắt đầu với một đề bài"}</h1></div>
        {chat ? <span className={`quality-badge quality-badge--${chat.status}`}>{chat.status.replaceAll("_", " ")}</span> : null}
      </header>
      <div className="chat-scroll">
        {chat ? (
          <>
            {(chat.messages || []).map((message) => (
              <article key={message.id} className={`chat-message ${message.role === "assistant" ? "harness-message" : "user-message"}`}>
                <span>{message.role === "assistant" ? "AI" : "YOU"}</span>
                <div><p>{message.content}</p></div>
              </article>
            ))}
            <article className="artifact-message">
              <span>STATEMENT ARTIFACT</span>
              <strong>{chat.problem_version.problem_id}</strong>
              <small>version {chat.problem_version.id.slice(-8)} · đã chuyển sang khung bên phải</small>
            </article>
            <GenerationProgress job={job} events={events} connection={connection} />
            {visible.length ? <ol className="event-timeline">{visible.map((event) => (
              <li key={event.sequence}><span>{String(event.sequence).padStart(2, "0")}</span><div><strong>{event.message}</strong><small>{event.stage}</small></div><time>{event.percent}%</time></li>
            ))}</ol> : null}
          </>
        ) : (
          <section className="chat-welcome">
            <span className="welcome-glyph">⌁</span>
            <h2>Một đề bài.<br />Một harness có bằng chứng.</h2>
            <p>Hãy nói cho AI bài bạn muốn tạo hoặc dán một đề có sẵn. Statement sẽ xuất hiện bên phải và testcase tự sinh ngầm.</p>
          </section>
        )}
      </div>
      <div className="chat-composer">
        <ChatComposer chat={chat} onStarted={onStarted} onNew={onNew} />
      </div>
    </main>
  );
}
