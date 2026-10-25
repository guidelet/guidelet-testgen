import type { Metadata } from "next";
import { HomeDashboard } from "./components/PlatformUI";

export const metadata: Metadata = { title: "KtoxzJudge — Viết code, nhận kết quả", description: "Online judge gọn cho Python 3 và C++20." };
export default function Home() { return <HomeDashboard />; }
