import { createHash, randomBytes } from "node:crypto";
import { sessionTtlMs } from "../shared/config.mjs";
import { HttpError } from "../shared/http.mjs";
import { newId, nowIso } from "../shared/db.mjs";

const COOKIE_NAME = "ktoxzjudge_session";

function tokenHash(token) {
  return createHash("sha256").update(token).digest("hex");
}

function parseCookies(req) {
  const result = {};
  for (const part of String(req.headers.cookie || "").split(";")) {
    const index = part.indexOf("=");
    if (index < 0) continue;
    result[part.slice(0, index).trim()] = decodeURIComponent(part.slice(index + 1).trim());
  }
  return result;
}

export function publicUser(row) {
  return {
    id: row.id,
    username: row.username,
    role: row.role,
    active: Boolean(row.active),
    mustChangePassword: Boolean(row.must_change_password),
    createdAt: row.created_at,
  };
}

export function getCurrentUser(req, db) {
  const token = parseCookies(req)[COOKIE_NAME];
  if (!token) return null;
  const now = nowIso();
  const row = db.prepare(`
    SELECT u.*, s.id AS session_id FROM sessions s
    JOIN users u ON u.id = s.user_id
    WHERE s.token_hash = ? AND s.expires_at > ? AND u.active = 1
  `).get(tokenHash(token), now);
  if (!row) return null;
  db.prepare("UPDATE sessions SET last_seen_at = ? WHERE id = ?").run(now, row.session_id);
  return row;
}

export function requireUser(req, db) {
  const user = getCurrentUser(req, db);
  if (!user) throw new HttpError(401, "AUTH_REQUIRED", "Bạn cần đăng nhập");
  return user;
}

export function requireAdmin(req, db) {
  const user = requireUser(req, db);
  if (user.role !== "ADMIN") throw new HttpError(403, "ADMIN_REQUIRED", "Chỉ admin được thực hiện thao tác này");
  return user;
}

export function createSession(res, db, userId) {
  const token = randomBytes(32).toString("base64url");
  const now = nowIso();
  const expires = new Date(Date.now() + sessionTtlMs);
  db.prepare(`
    INSERT INTO sessions (id, token_hash, user_id, expires_at, created_at, last_seen_at)
    VALUES (?, ?, ?, ?, ?, ?)
  `).run(newId("ses"), tokenHash(token), userId, expires.toISOString(), now, now);
  const secure = process.env.KTOXZJUDGE_SECURE_COOKIES === "1" ? "; Secure" : "";
  res.setHeader("set-cookie", `${COOKIE_NAME}=${encodeURIComponent(token)}; HttpOnly; Path=/; SameSite=Lax; Max-Age=${Math.floor(sessionTtlMs / 1000)}${secure}`);
}

export function destroySession(req, res, db) {
  const token = parseCookies(req)[COOKIE_NAME];
  if (token) db.prepare("DELETE FROM sessions WHERE token_hash = ?").run(tokenHash(token));
  res.setHeader("set-cookie", `${COOKIE_NAME}=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0`);
}
