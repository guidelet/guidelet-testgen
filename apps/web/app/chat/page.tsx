import type { Metadata } from "next";
import { CurrentChatPage } from "@/features/current-chat/CurrentChatPage";

export const metadata: Metadata = {
  title: "AI Testcase Harness",
  description: "Chat với AI để tạo statement, sinh testcase và chấm code.",
};

export default function ChatPage() {
  return <CurrentChatPage />;
}
