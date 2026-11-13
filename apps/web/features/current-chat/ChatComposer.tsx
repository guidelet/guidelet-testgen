"use client";

import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import type { Chat } from "@/shared/api/types";
import { API_BASE, productApi } from "@/shared/api/client";
import { getEditorDraft } from "@/shared/editorDraft";

export function ChatComposer({
  chat,
  onStarted,
  onUpdated,
  onStream,
  onNew,
}: {
  chat: Chat | null;
  onStarted: (chat: Chat) => void;
  onUpdated: (chat: Chat) => void;
  onStream: (content: string | null) => void;
  onNew: () => void;
}) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [problems, setProblems] = useState<{ id: string; title: string; statement: string }[]>([]);
  const [selectedProblem, setSelectedProblem] = useState("");
  const streamed = useRef("");

  useEffect(() => {
    setBusy(false); setRunId(null); setError("");
    streamed.current = "";
    onStream(null);
    if (!chat?.id) return;
    let active = true;
    void productApi.listRuns(chat.id).then((runs) => {
      if (!active) return;
      const ongoing = runs.find((run) => run.status === "queued" || run.status === "running");
      if (ongoing) { setRunId(ongoing.id); setBusy(true); }
    }).catch(() => undefined);
    return () => { active = false; };
  }, [chat?.id]);

  useEffect(() => {
    void fetch("/api/v1/problems", { credentials: "include" })
      .then((response) => response.json())
      .then((data) => setProblems(data.problems || []))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!chat || !runId) return;
    const chatId = chat.id;
    let finished = false;
    let cursor = 0;
    streamed.current = "";
    onStream("");
    const source = new EventSource(`${API_BASE}/v1/chats/${chatId}/runs/${runId}/events`);
    async function checkpoint(run: { status: string; error: string | null }) {
        if (finished) return;
        if (!["succeeded", "failed", "canceled"].includes(run.status)) return;
        finished = true;
        source.close();
        setRunId(null);
        setBusy(false);
        if (run.error) setError(run.error);
        onUpdated(await productApi.getChat(chatId));
        onStream(null);
    }
    source.addEventListener("delta", (event) => {
      try {
        const payload = JSON.parse((event as MessageEvent).data) as { delta?: string };
        const eventId = Number((event as MessageEvent).lastEventId);
        if (!finished && payload.delta && eventId > cursor) {
          cursor = eventId;
          streamed.current += payload.delta;
          onStream(streamed.current);
        }
      } catch { /* Ignore a malformed stream frame. */ }
    });
    source.addEventListener("checkpoint", (event) => {
      try {
        cursor = Math.max(cursor, Number((event as MessageEvent).lastEventId) || 0);
        void checkpoint(JSON.parse((event as MessageEvent).data));
      }
      catch { /* Polling remains the recovery path for malformed frames. */ }
    });
    source.onerror = () => source.close();
    const timer = window.setInterval(() => {
      if (finished) return;
      void productApi.getRunUpdates(chatId, runId, cursor).then(({ run, events }) => {
        for (const event of events) {
          if (event.id <= cursor) continue;
          cursor = event.id;
          if (event.status === "delta" && event.delta) {
            streamed.current += event.delta;
            onStream(streamed.current);
          }
        }
        void checkpoint(run);
      }).catch(() => undefined);
    }, 800);
    return () => { source.close(); window.clearInterval(timer); };
  }, [chat?.id, runId]);

  async function send() {
    const content = message.trim();
    if (!content || busy) return;
    setBusy(true);
    setError("");
    try {
      if (chat) {
        await productApi.sendMessage(chat.id, content, getEditorDraft(chat.id));
        setMessage("");
        onUpdated(await productApi.getChat(chat.id));
        const runs = await productApi.listRuns(chat.id);
        setRunId(runs[0]?.id || null);
      } else {
        const created = await productApi.startChat(content);
        setMessage("");
        onStarted(created);
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "AI chưa thể tạo statement");
      setBusy(false);
    } finally {
      if (!chat) setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send();
  }

  function keyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  }

  if (chat?.deleted_at) {
    return <p className="composer-existing">Khôi phục cuộc chat để tiếp tục trò chuyện.</p>;
  }

  return (
    <div>
    {!chat && problems.length ? <div className="problem-picker">
      <select value={selectedProblem} onChange={(event) => setSelectedProblem(event.target.value)} aria-label="Chọn bài tập có sẵn">
        <option value="">Chọn bài tập có sẵn…</option>
        {problems.map((problem) => <option key={problem.id} value={problem.id}>{problem.title}</option>)}
      </select>
      <button type="button" disabled={!selectedProblem || busy} onClick={() => {
        const problem = problems.find((item) => item.id === selectedProblem);
        if (!problem) return;
        setBusy(true);
        void productApi.createChat({ problem_id: problem.id, title: problem.title, statement: problem.statement, generate_testcases: false })
          .then(onStarted)
          .catch((error) => setError(error instanceof Error ? error.message : "Không thêm được bài tập"))
          .finally(() => setBusy(false));
      }}>Thêm vào chat</button>
    </div> : null}
    <form className="ai-composer" onSubmit={submit}>
      {chat ? <p className="composer-code-notice" role="note">
        👁 AI đọc được code bạn đang viết ở khung bên phải để góp ý (chỉ ra một lỗi mỗi lần, không đưa code).
        Sau mỗi lần góp ý, cần chờ 5 phút mới được góp ý code tiếp.
      </p> : null}
      <textarea
        value={message}
        onChange={(event) => setMessage(event.target.value)}
        onKeyDown={keyDown}
        disabled={busy}
        rows={3}
        aria-label="Tin nhắn cho AI harness"
        placeholder={chat ? "Hỏi tiếp về bài tập này…" : "Mô tả bài toán hoặc yêu cầu AI tạo một bài mới…"}
      />
      <div className="composer-actions">
        <span>{busy ? "AI đang dựng statement…" : "Enter để gửi · Shift+Enter để xuống dòng"}</span>
        <div>{chat ? <button type="button" onClick={onNew} aria-label="Cuộc chat mới">＋</button> : null}
        {runId && chat ? <button type="button" onClick={() => void productApi.cancelRun(chat.id, runId)} aria-label="Dừng phản hồi">■</button> : null}
        <button type="submit" disabled={busy || !message.trim()} aria-label="Gửi tin nhắn">
          {busy ? "…" : "↑"}
        </button></div>
      </div>
      {error ? <p className="form-error">{error}</p> : null}
    </form>
    </div>
  );
}
