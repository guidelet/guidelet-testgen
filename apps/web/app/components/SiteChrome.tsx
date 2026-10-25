"use client";

import { useEffect, useState } from "react";

type HeaderUser = { username: string; role: "ADMIN" | "USER"; mustChangePassword: boolean };

function apiUrl(path: string) {
  const base = process.env.NEXT_PUBLIC_PLATFORM_API_URL || `${window.location.protocol}//${window.location.hostname}:8080`;
  return `${base}${path}`;
}

export function SiteHeader() {
  // Native anchors avoid vinext's failing RSC client navigation in production.
  const [user, setUser] = useState<HeaderUser | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    fetch(apiUrl("/api/v1/auth/me"), { credentials: "include" })
      .then((response) => response.json())
      .then((data: unknown) => setUser((data as { user?: HeaderUser | null }).user || null))
      .catch(() => setUser(null))
      .finally(() => setReady(true));
  }, []);

  async function logout() {
    await fetch(apiUrl("/api/v1/auth/logout"), { method: "POST", credentials: "include", headers: { "content-type": "application/json" }, body: "{}" });
    window.location.replace("/");
  }

  return (
    <header className="topbar">
      <a className="brand" href="/" aria-label="KtoxzJudge — trang chủ">
        <span className="brand-mark" aria-hidden="true">KJ</span>
        <span><strong>KtoxzJudge</strong><small>ship code, see truth.</small></span>
      </a>
      <nav className="site-nav" aria-label="Điều hướng chính">
        <a href="/#problems">Bài tập</a><a href="/chat">AI Testcase</a><a href="/queue">Hàng chờ</a><a href="/submissions">Lịch sử</a>{user?.role === "ADMIN" ? <a href="/admin/problems">Quản lý đề</a> : null}
      </nav>
      <div className="account-nav">
        {!ready ? <span className="muted">…</span> : user ? <><a href="/account" className={user.mustChangePassword ? "password-required" : ""}>{user.username} · {user.role}</a><button type="button" onClick={logout}>Đăng xuất</button></> : <a className="primary-action" href="/login">Đăng nhập</a>}
      </div>
    </header>
  );
}

export function SiteFooter() {
  return <footer className="site-footer"><strong>KtoxzJudge</strong><span>Python 3 · C++20 · stdin/stdout</span><span>AI Testcase Harness</span></footer>;
}
