import path from "node:path";
import { fileURLToPath } from "node:url";

const sharedDir = path.dirname(fileURLToPath(import.meta.url));
export const projectRoot = path.resolve(sharedDir, "..", "..");
export const dbPath = path.resolve(
  process.env.KTOXZJUDGE_DB_PATH || path.join(projectRoot, "data", "ktoxzjudge.db"),
);

export const platformPort = Number(process.env.PLATFORM_PORT || 8080);
export const llmPort = Number(process.env.LLM_PORT || 8082);
export const maxSourceBytes = Number(process.env.MAX_SOURCE_BYTES || 64 * 1024);
export const maxOutputBytes = Number(process.env.MAX_OUTPUT_BYTES || 64 * 1024);
export const adminUsername = process.env.KTOXZJUDGE_ADMIN_USERNAME || "admin";
export const adminPassword = process.env.KTOXZJUDGE_ADMIN_PASSWORD || "admin12345";
export const adminUsesTemporaryPassword = !process.env.KTOXZJUDGE_ADMIN_PASSWORD;
export const sessionTtlMs = Number(process.env.SESSION_TTL_MS || 7 * 24 * 60 * 60 * 1000);
