import type { Metadata } from "next";
import { headers } from "next/headers";
import "katex/dist/katex.min.css";
import "./globals.css";
import { SiteFooter, SiteHeader } from "./components/SiteChrome";

export async function generateMetadata(): Promise<Metadata> {
  const requestHeaders = await headers();
  const host = requestHeaders.get("x-forwarded-host") || requestHeaders.get("host") || "localhost:3000";
  const protocol = requestHeaders.get("x-forwarded-proto") || (host.startsWith("localhost") ? "http" : "https");
  const imageUrl = `${protocol}://${host}/og.png`;
  return {
    title: { default: "KtoxzJudge", template: "%s · KtoxzJudge" },
    description: "Nền tảng chấm code tối giản cho Python và C++.",
    openGraph: { title: "KtoxzJudge", description: "Ship code. See truth.", images: [{ url: imageUrl, width: 1536, height: 1024, alt: "KtoxzJudge với ba testcase AC" }] },
    twitter: { card: "summary_large_image", images: [imageUrl] },
  };
}

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="vi"><body><div className="app-shell"><SiteHeader />{children}<SiteFooter /></div></body></html>;
}
