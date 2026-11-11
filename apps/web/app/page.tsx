import type { Metadata } from "next";
import { HomeDashboard } from "./components/PlatformUI";

export const metadata: Metadata = { title: "KtoxzJudge — Viết code, nhận kết quả", description: "Online judge cho Python 3, C++20, C và Java." };
export default function Home() { return <HomeDashboard />; }
