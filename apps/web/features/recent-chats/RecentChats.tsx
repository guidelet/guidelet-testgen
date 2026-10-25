import type { Chat } from "@/shared/api/types";

const STATUS: Record<string, string> = {
  statement_ready: "Đã nhận đề",
  generation_queued: "Đang chờ",
  generating: "Đang sinh test",
  certifying: "Đang chứng nhận",
  ready: "Sẵn sàng",
  degraded_ready: "Degraded",
  failed: "Thất bại",
  canceled: "Đã hủy",
};

export function RecentChats({
  chats,
  selectedId,
  collapsed,
  onSelect,
  onToggle,
  onNew,
}: {
  chats: Chat[];
  selectedId: string | null;
  collapsed: boolean;
  onSelect: (chat: Chat) => void | Promise<void>;
  onToggle: () => void;
  onNew: () => void;
}) {
  return (
    <aside className={`recent-panel${collapsed ? " is-collapsed" : ""}`}>
      <div className="recent-head">
        <div><small>WORKSPACE</small><strong>{collapsed ? "RC" : "Recently Chat"}</strong></div>
        <div className="recent-actions">
          {!collapsed ? <button type="button" onClick={onNew} aria-label="Tạo cuộc chat mới">＋</button> : null}
          <button type="button" onClick={onToggle} aria-label={collapsed ? "Mở danh sách chat" : "Thu gọn danh sách chat"}>{collapsed ? "›" : "‹"}</button>
        </div>
      </div>
      {!collapsed ? (
        <div className="recent-list">
          {chats.length ? chats.map((chat) => (
            <button
              type="button"
              key={chat.id}
              className={chat.id === selectedId ? "recent-item active" : "recent-item"}
              onClick={() => onSelect(chat)}
            >
              <span className={`chat-state chat-state--${chat.status}`} />
              <span><strong>{chat.title}</strong><small>{chat.problem_version.problem_id} · {STATUS[chat.status] || chat.status}</small></span>
              <time>{new Date(chat.updated_at).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" })}</time>
            </button>
          )) : <p className="recent-empty">Chưa có bài gần đây.</p>}
        </div>
      ) : null}
    </aside>
  );
}
