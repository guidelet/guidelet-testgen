"use client";

import { useCallback, useEffect, useState } from "react";
import { productApi } from "@/shared/api/client";
import type { Chat } from "@/shared/api/types";
import { RecentChats } from "@/features/recent-chats/RecentChats";
import { StatementPane } from "@/features/statement/StatementPane";
import { CodeEditorPane } from "@/features/submission/CodeEditorPane";
import { useGenerationProgress } from "@/features/generation-progress/useGenerationProgress";
import { CurrentChat } from "./CurrentChat";

export function CurrentChatPage() {
  const [chats, setChats] = useState<Chat[]>([]);
  const [selected, setSelected] = useState<Chat | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [connected, setConnected] = useState(false);
  const [view, setView] = useState<"active" | "archived" | "trash">("active");
  const [authRequired, setAuthRequired] = useState(false);
  const [manageError, setManageError] = useState("");
  const { job, events, connection } = useGenerationProgress(selected?.generation_job_id || null);

  useEffect(() => {
    if (window.matchMedia("(max-width: 1120px)").matches) setCollapsed(true);
  }, []);

  const refresh = useCallback(async (preferredId?: string) => {
    try {
      const recent = await productApi.listChats(100, view);
      setChats(recent);
      const fallbackId = preferredId || recent[0]?.id;
      setSelected(fallbackId ? await productApi.getChat(fallbackId) : null);
      setConnected(true);
      setAuthRequired(false);
    } catch (error) {
      setConnected(false);
      setAuthRequired(error instanceof Error && error.message.includes("đăng nhập"));
    }
  }, [view]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!selected?.id) return;
    const chatId = selected.id;
    const timer = window.setInterval(() => {
      void productApi.getChat(chatId).then((chat) => {
        setSelected((current) => current?.id === chatId ? chat : current);
        setChats((current) => current.map((item) => item.id === chatId ? chat : item));
      }).catch(() => undefined);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [selected?.id]);
  useEffect(() => {
    if (!selected || !job || !["succeeded", "failed", "canceled"].includes(job.status)) return;
    void productApi.getChat(selected.id).then((chat) => {
      setSelected(chat);
      setChats((current) => current.map((item) => item.id === chat.id ? chat : item));
    });
  }, [job?.status, selected?.id]);

  function started(chat: Chat) {
    setSelected(chat);
    setChats((current) => [chat, ...current.filter((item) => item.id !== chat.id)]);
    setConnected(true);
  }

  async function selectChat(chat: Chat) {
    try {
      setSelected(await productApi.getChat(chat.id));
    } catch {
      setConnected(false);
    }
  }

  async function manage(chat: Chat, action: "rename" | "archive" | "unarchive" | "delete" | "restore") {
    setManageError("");
    try {
      if (action === "rename") {
        const title = window.prompt("Tên mới", chat.title);
        if (title === null || !title.trim()) return;
        await productApi.renameChat(chat.id, title);
      } else if (action === "archive") await productApi.archiveChat(chat.id);
      else if (action === "unarchive") await productApi.unarchiveChat(chat.id);
      else if (action === "delete") await productApi.deleteChat(chat.id);
      else await productApi.restoreChat(chat.id);
      await refresh(selected?.id === chat.id ? undefined : selected?.id);
    } catch (error) {
      setManageError(error instanceof Error ? error.message : "Không cập nhật được cuộc chat");
    }
  }

  async function revise(statement: string) {
    if (!selected) return;
    const updated = await productApi.reviseStatement(selected.id, statement);
    await refresh(updated.id);
  }

  return (
    <div className="product-shell">
      <div className="harness-context-bar">
        <div><small>AI TESTCASE</small><strong>Cuộc trò chuyện</strong></div>
        <div className={connected ? "harness-service online" : "harness-service"}><i />{connected ? "Đã kết nối" : "Mất kết nối"}</div>
      </div>
      {authRequired ? <div className="chat-auth-required"><p>Đăng nhập để xem lại bài tập và cuộc trò chuyện của bạn.</p><a href="/login?returnTo=%2Fchat">Đăng nhập</a></div> : null}
      {manageError ? <div className="chat-auth-required" role="alert">{manageError}</div> : null}
      <div className={`product-grid${collapsed ? " recent-collapsed" : ""}`}>
        <RecentChats chats={chats} selectedId={selected?.id || null} collapsed={collapsed} view={view} onView={setView} onManage={manage} onSelect={selectChat} onToggle={() => setCollapsed((value) => !value)} onNew={() => setSelected(null)} />
        <CurrentChat chat={selected} job={job} events={events} connection={connection} onStarted={started} onUpdated={(chat) => started(chat)} onNew={() => setSelected(null)} />
        <div className="workbench">
          <StatementPane chat={selected} onRevise={revise} />
          <CodeEditorPane chat={selected} />
        </div>
      </div>
    </div>
  );
}
