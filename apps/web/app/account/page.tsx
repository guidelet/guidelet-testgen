import type { Metadata } from "next";
import { AccountPage } from "../components/PlatformUI";
export const metadata: Metadata = { title: "Tài khoản" };
export default function MyAccountPage() { return <AccountPage />; }
