import type { Metadata } from "next";
import { SubmissionsPage } from "../components/PlatformUI";
export const metadata: Metadata = { title: "Hàng chờ" };
export default function QueuePage() { return <SubmissionsPage queueOnly />; }
