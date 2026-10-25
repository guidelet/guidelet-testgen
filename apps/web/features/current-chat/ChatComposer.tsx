"use client";

import { FormEvent, KeyboardEvent, useState } from "react";
import type { Chat } from "@/shared/api/types";
import { productApi } from "@/shared/api/client";

export function ChatComposer({
  chat,
  onStarted,
  onNew,
}: {
  chat: Chat | null;
  onStarted: (chat: Chat) => void;
  onNew: () => void;
}) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function send() {
    const content = message.trim();
    if (!content || busy || chat) return;
    setBusy(true);
    setError("");
    try {
      const created = await productApi.startChat(content);
      setMessage("");
      onStarted(created);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "AI chưa thể tạo statement");
    } finally {
      setBusy(false);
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

  if (chat) {
    return (
      <div className="composer-existing">
        <p>Statement đang được quản lý như một artifact của cuộc chat này.</p>
        <button type="button" onClick={onNew}>＋ Cuộc chat mới</button>
      </div>
    );
  }

  return (
    <form className="ai-composer" onSubmit={submit}>
      <textarea
        value={message}
        onChange={(event) => setMessage(event.target.value)}
        onKeyDown={keyDown}
        disabled={busy}
        rows={3}
        aria-label="Tin nhắn cho AI harness"
        placeholder="Mô tả bài toán, dán nguyên đề bài, hoặc yêu cầu AI tạo một bài mới…"
      />
      <div className="composer-actions">
        <span>{busy ? "AI đang dựng statement…" : "Enter để gửi · Shift+Enter để xuống dòng"}</span>
        <button type="submit" disabled={busy || !message.trim()} aria-label="Gửi tin nhắn">
          {busy ? "…" : "↑"}
        </button>
      </div>
      {error ? <p className="form-error">{error}</p> : null}
    </form>
  );
}
