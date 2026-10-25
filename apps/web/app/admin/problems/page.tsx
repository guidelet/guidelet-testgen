import type { Metadata } from "next";
import { ProblemTreeAdmin } from "../../components/ProblemTreeAdmin";
export const metadata: Metadata = { title: "Quản lý đề" };
export default function AdminProblemsPage() { return <ProblemTreeAdmin />; }
