import type { Chat } from "@/shared/api/types";

const STATUS: Record<string, string> = {
  statement_ready: "Đã nhận đề",
  generation_queued: "Đang chờ",
  generating: "Đang sinh test",
  certifying: "Đang chứng nhận",
  ready: "Sẵn sàng",
  degraded_ready: "Sẵn sàng một phần",
  failed: "Thất bại",
  canceled: "Đã hủy",
};

export function RecentChats({
  chats,
  selectedId,
  collapsed,
  view,
  onView,
  onManage,
  onSelect,
  onToggle,
  onNew,
}: {
  chats: Chat[];
  selectedId: string | null;
  collapsed: boolean;
  view: "active" | "archived" | "trash";
  onView: (view: "active" | "archived" | "trash") => void;
  onManage: (chat: Chat, action: "rename" | "archive" | "unarchive" | "delete" | "restore") => void | Promise<void>;
  onSelect: (chat: Chat) => void | Promise<void>;
  onToggle: () => void;
  onNew: () => void;
}) {
  return (
    <aside className={`recent-panel${collapsed ? " is-collapsed" : ""}`}>
      <div className="recent-head">
        <div><small>WORKSPACE</small><strong>{collapsed ? "Chat" : "Cuộc trò chuyện"}</strong></div>
        <div className="recent-actions">
          {!collapsed ? <button type="button" onClick={onNew} aria-label="Tạo cuộc chat mới">＋</button> : null}
          <button type="button" onClick={onToggle} aria-label={collapsed ? "Mở danh sách chat" : "Thu gọn danh sách chat"}>{collapsed ? "›" : "‹"}</button>
        </div>
      </div>
      {!collapsed ? (
        <div className="recent-filters">
          <button type="button" className={view === "active" ? "active" : ""} onClick={() => onView("active")}>Gần đây</button>
          <button type="button" className={view === "archived" ? "active" : ""} onClick={() => onView("archived")}>Archive</button>
          <button type="button" className={view === "trash" ? "active" : ""} onClick={() => onView("trash")}>Đã xóa</button>
        </div>
      ) : null}
      {!collapsed ? (
        <div className="recent-list">
          {chats.length ? chats.map((chat) => (
            <div className="recent-row" key={chat.id}>
            <button
              type="button"
              className={chat.id === selectedId ? "recent-item active" : "recent-item"}
              onClick={() => onSelect(chat)}
            >
              <span className={`chat-state chat-state--${chat.status}`} />
              <span><strong>{chat.title}</strong><small>{chat.problem_version.problem_id} · {STATUS[chat.status] || chat.status}</small></span>
              <time>{new Date(chat.updated_at).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" })}</time>
            </button>
            <details className="recent-menu"><summary aria-label={`Tùy chọn ${chat.title}`}>⋯</summary><div>
              {view !== "trash" ? <button type="button" onClick={() => void onManage(chat, "rename")}>Đổi tên</button> : null}
              {view === "active" ? <button type="button" onClick={() => void onManage(chat, "archive")}>Archive</button> : null}
              {view === "archived" ? <button type="button" onClick={() => void onManage(chat, "unarchive")}>Bỏ archive</button> : null}
              {view === "trash" ? <button type="button" onClick={() => void onManage(chat, "restore")}>Khôi phục</button> : <button type="button" onClick={() => void onManage(chat, "delete")}>Xóa</button>}
            </div></details>
            </div>
          )) : <p className="recent-empty">Chưa có bài gần đây.</p>}
        </div>
      ) : null}
    </aside>
  );
}
