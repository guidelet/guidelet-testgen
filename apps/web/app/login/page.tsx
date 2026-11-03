import type { Metadata } from "next";
import { LoginPage } from "../components/PlatformUI";
export const metadata: Metadata = { title: "Đăng nhập" };
export default function SignInPage() { return <LoginPage />; }
