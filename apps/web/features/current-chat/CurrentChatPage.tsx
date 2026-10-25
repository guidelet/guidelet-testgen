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
  const { job, events, connection } = useGenerationProgress(selected?.generation_job_id || null);

  const refresh = useCallback(async (preferredId?: string) => {
    try {
      const recent = await productApi.listChats();
      setChats(recent);
      const fallbackId = preferredId || recent[0]?.id;
      setSelected(fallbackId ? await productApi.getChat(fallbackId) : null);
      setConnected(true);
    } catch {
      setConnected(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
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

  return (
    <div className="product-shell">
      <div className="harness-context-bar">
        <div><small>AI TESTCASE HARNESS</small><strong>Current Chat</strong></div>
        <div className={connected ? "harness-service online" : "harness-service"}><i />{connected ? "API CONNECTED" : "API OFFLINE"}</div>
      </div>
      <div className={`product-grid${collapsed ? " recent-collapsed" : ""}`}>
        <RecentChats chats={chats} selectedId={selected?.id || null} collapsed={collapsed} onSelect={selectChat} onToggle={() => setCollapsed((value) => !value)} onNew={() => setSelected(null)} />
        <CurrentChat chat={selected} job={job} events={events} connection={connection} onStarted={started} onNew={() => setSelected(null)} />
        <div className="workbench">
          <StatementPane chat={selected} />
          <CodeEditorPane chat={selected} />
        </div>
      </div>
    </div>
  );
}
