"use client";

import { useEffect, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { readJsonResponse } from "@/shared/api/readJsonResponse";

const PLATFORM = process.env.NEXT_PUBLIC_PLATFORM_API_URL || "";

type Chat = {
  id: string; owner_id: string; title: string; status: string; updated_at: string;
  archived_at: string | null; deleted_at: string | null;
  active_suite_id: string | null;
  problem_version: { problem_id: string; statement: string };
};
type Detail = Chat & {
  messages: { id: string; role: string; content: string; created_at: string }[];
  testcases: { ordinal: number; input: string; expected: string | null; family: string }[];
  suite_status: string | null;
  testcase_error: string | null;
};

async function readJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { credentials: "include", cache: "no-store" });
  return readJsonResponse<T>(response, url);
}

async function readAllChats(): Promise<Chat[]> {
  const result: Chat[] = [];
  const pageSize = 500;
  while (true) {
    const page = await readJson<Chat[]>(`/api/testgen/v1/admin-chats?limit=${pageSize}&offset=${result.length}`);
    result.push(...page);
    if (page.length < pageSize) return result;
  }
}

export function AiProblemArchive({ onBack }: { onBack: () => void }) {
  const [chats, setChats] = useState<Chat[]>([]);
  const [users, setUsers] = useState<Record<string, string>>({});
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [section, setSection] = useState<"statement" | "tests" | "chat">("statement");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    void Promise.all([
      readAllChats(),
      readJson<{ users: { id: string; username: string }[] }>(`${PLATFORM}/api/v1/users`),
    ]).then(([items, accounts]) => {
      setChats(items);
      setUsers(Object.fromEntries(accounts.users.map((item) => [item.id, item.username])));
      setSelectedId(items[0]?.id || "");
    }).catch((reason) => setError(reason instanceof Error ? reason.message : "Không tải được kho AI"))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    setDetail(null);
    void readJson<Detail>(`/api/testgen/v1/admin-chats/${encodeURIComponent(selectedId)}`)
      .then((item) => { if (active) setDetail(item); })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : "Không tải được bài"); });
    return () => { active = false; };
  }, [selectedId]);

  const visible = useMemo(() => chats.filter((chat) =>
    `${chat.title} ${chat.problem_version.problem_id} ${users[chat.owner_id] || chat.owner_id}`
      .toLowerCase().includes(query.toLowerCase())), [chats, query, users]);

  return <main className="tree-admin-shell ai-archive-shell">
    <aside className="problem-tree-sidebar">
      <div className="tree-sidebar-head"><div><span className="tree-caption">ADMIN · PRIVATE</span><strong>Đề và chat từ AI</strong></div></div>
      <button className="ai-archive-switch" type="button" onClick={onBack}>← Kho đề chung</button>
      <input className="tree-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Tìm đề hoặc tài khoản…" aria-label="Tìm đề hoặc tài khoản" />
      <nav className="problem-tree" aria-label="Đề AI của người dùng">
        {visible.map((chat) => <button key={chat.id} type="button" className={`ai-archive-item ${selectedId === chat.id ? "active" : ""}`} onClick={() => { setSelectedId(chat.id); setSection("statement"); setError(""); }}>
          <strong>{chat.title}</strong><small>{users[chat.owner_id] || chat.owner_id} · {chat.deleted_at ? "Đã xóa" : chat.archived_at ? "Archive" : chat.status}</small>
        </button>)}
      </nav>
      <div className="tree-sidebar-foot">{loading ? "Đang tải…" : `${visible.length} cuộc trò chuyện · chỉ admin xem được`}</div>
    </aside>
    <section className="tree-editor-area">
      <header className="tree-editor-bar"><div><span>AI · PRIVATE</span><strong>{detail?.title || (loading ? "Đang tải…" : "Chọn một bài")}</strong></div></header>
      {error && <div className="tree-message" role="alert">{error}</div>}
      {detail && <div className="ai-archive-content">
        <div className="ai-archive-meta"><span>Người tạo: <strong>{users[detail.owner_id] || detail.owner_id}</strong></span><span>Mã bài: {detail.problem_version.problem_id}</span><span>{new Date(detail.updated_at).toLocaleString("vi-VN")}</span></div>
        <div className="ai-archive-tabs" role="tablist" aria-label="Nội dung bài AI">
          <button className={section === "statement" ? "active" : ""} onClick={() => setSection("statement")}>Đề bài</button>
          <button className={section === "tests" ? "active" : ""} onClick={() => setSection("tests")}>Testcase ({detail.testcases.length})</button>
          <button className={section === "chat" ? "active" : ""} onClick={() => setSection("chat")}>Đoạn chat ({detail.messages.length})</button>
        </div>
        {section === "statement" && <article className="ai-archive-statement markdown-preview"><ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>{detail.problem_version.statement}</ReactMarkdown></article>}
        {section === "tests" && <div className="ai-archive-tests">{detail.testcases.length ? detail.testcases.map((test) => <details key={test.ordinal} className="ai-archive-test"><summary>Test {test.ordinal}{test.family ? ` · ${test.family}` : ""}</summary><div className="test-data-grid"><div><strong>INPUT</strong><pre>{test.input}</pre></div><div><strong>EXPECTED OUTPUT</strong><pre>{test.expected ?? "Chưa có output kỳ vọng"}</pre></div></div></details>) : <p>{detail.testcase_error || (detail.active_suite_id ? "Chưa đọc được testcase." : "Bài này chưa có bộ testcase hoàn thành.")}</p>}</div>}
        {section === "chat" && <div className="ai-archive-messages">{detail.messages.length ? detail.messages.map((item) => <article key={item.id} className="ai-archive-message"><header><strong>{item.role === "user" ? users[detail.owner_id] || "Người dùng" : "AI"}</strong><time>{new Date(item.created_at).toLocaleString("vi-VN")}</time></header><div className="ai-archive-message-body"><ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>{item.content}</ReactMarkdown></div></article>) : <p>Chưa có tin nhắn trong cuộc trò chuyện này.</p>}</div>}
      </div>}
    </section>
  </main>;
}
