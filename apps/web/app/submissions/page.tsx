import type { Metadata } from "next";
import { SubmissionsPage } from "../components/PlatformUI";
export const metadata: Metadata = { title: "Lịch sử chấm" };
export default function HistoryPage() { return <SubmissionsPage />; }
