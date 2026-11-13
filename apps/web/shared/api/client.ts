import type { Chat, CreateChatPayload, GenerationJob, Submission } from "./types";
import { readJsonResponse } from "./readJsonResponse";

export const API_BASE = (process.env.NEXT_PUBLIC_TESTGEN_API_URL || "/api/testgen").replace(/\/$/, "");

export function apiHeaders(extra?: HeadersInit): HeadersInit {
  return {
    "content-type": "application/json",
    ...extra,
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: apiHeaders(init?.headers),
    cache: "no-store",
  });
  return readJsonResponse<T>(response, `${API_BASE}${path}`);
}

export const productApi = {
  listChats: (limit = 100, view: "active" | "archived" | "trash" = "active") => request<Chat[]>(`/v1/chats?limit=${limit}&archived=${view === "archived"}&deleted=${view === "trash"}`),
  getChat: (chatId: string) => request<Chat>(`/v1/chats/${chatId}`),
  createChat: (payload: CreateChatPayload) => request<Chat>("/v1/chats", {
    method: "POST",
    body: JSON.stringify({ generate_testcases: true, ...payload }),
  }),
  startChat: (message: string) => request<Chat>("/v1/chats/from-message", {
    method: "POST",
    body: JSON.stringify({ message, generate_testcases: false }),
  }),
  sendMessage: (chatId: string, content: string, editor?: { language: string; source: string } | null) =>
    request<{ id: string }>(`/v1/chats/${chatId}/messages`, {
      method: "POST",
      body: JSON.stringify(editor ? { content, editor_code: editor.source, editor_language: editor.language } : { content }),
    }),
  listRuns: (chatId: string) => request<{ id: string; status: string; error: string | null }[]>(`/v1/chats/${chatId}/runs`),
  getRun: (chatId: string, runId: string) => request<{ id: string; status: string; error: string | null }>(`/v1/chats/${chatId}/runs/${runId}`),
  getRunUpdates: (chatId: string, runId: string, after: number) => request<{
    run: { id: string; status: string; error: string | null };
    events: { id: number; status: string; delta?: string | null }[];
  }>(`/v1/chats/${chatId}/runs/${runId}/updates?after=${after}`),
  cancelRun: (chatId: string, runId: string) => request<{ id: string; status: string }>(`/v1/chats/${chatId}/runs/${runId}`, { method: "DELETE" }),
  renameChat: (chatId: string, title: string) => request<Chat>(`/v1/chats/${chatId}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  archiveChat: (chatId: string) => request<Chat>(`/v1/chats/${chatId}/archive`, { method: "POST" }),
  unarchiveChat: (chatId: string) => request<Chat>(`/v1/chats/${chatId}/unarchive`, { method: "POST" }),
  deleteChat: (chatId: string) => request<Chat>(`/v1/chats/${chatId}`, { method: "DELETE" }),
  restoreChat: (chatId: string) => request<Chat>(`/v1/chats/${chatId}/restore`, { method: "POST" }),
  reviseStatement: (chatId: string, statement: string) => request<Chat>(`/v1/chats/${chatId}/statement-versions`, { method: "POST", body: JSON.stringify({ statement }) }),
  startGeneration: (chatId: string) => request<GenerationJob>(`/v1/chats/${chatId}/generation-jobs`, { method: "POST", body: "{}" }),
  getGenerationJob: (jobId: string) => request<GenerationJob>(`/v1/generation-jobs/${jobId}`),
  cancelGeneration: (jobId: string) => request<GenerationJob>(`/v1/generation-jobs/${jobId}`, {
    method: "DELETE",
  }),
  // Chat submissions are judged by the Platform queue (same worker as the problem archive).
  submitCode: async (chatId: string, language: import("./types").SubmissionLanguage, source: string) =>
    fromPlatform(chatId, (await platformRequest<{ submission: PlatformSubmission }>(`/api/v1/chats/${chatId}/submissions`, {
      method: "POST",
      body: JSON.stringify({ language, source }),
    })).submission),
  getSubmission: async (submissionId: string, chatId = "") =>
    fromPlatform(chatId, (await platformRequest<{ submission: PlatformSubmission }>(`/api/v1/submissions/${submissionId}`)).submission),
};

const PLATFORM_BASE = (process.env.NEXT_PUBLIC_PLATFORM_API_URL || "").replace(/\/$/, "");

async function platformRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${PLATFORM_BASE}${path}`, {
    ...init,
    headers: apiHeaders(init?.headers),
    credentials: "include",
    cache: "no-store",
  });
  return readJsonResponse<T>(response, `${PLATFORM_BASE}${path}`);
}

type PlatformSubmission = {
  id: string;
  problemId: string;
  language: import("./types").SubmissionLanguage;
  status: string;
  verdict: string | null;
  compileOutput: string | null;
  testCount: number;
  createdAt: string;
  startedAt: string | null;
  completedAt: string | null;
  tests: { ordinal: number; verdict: string }[];
  hint?: Submission["hint"];
};

function fromPlatform(chatId: string, row: PlatformSubmission): Submission {
  const status = row.status === "QUEUED" ? "queued" : ["COMPILING", "RUNNING"].includes(row.status) ? "running" : "completed";
  const verdict = status !== "completed" ? null : row.verdict === "IE" ? "INFRA" : (row.verdict as Submission["verdict"]);
  return {
    id: row.id,
    chat_id: chatId,
    suite_id: row.problemId,
    language: row.language,
    source_sha256: "",
    status,
    verdict,
    passed_cases: row.tests.filter((test) => test.verdict === "AC").length,
    total_cases: row.testCount,
    error: row.compileOutput,
    created_at: row.createdAt,
    started_at: row.startedAt,
    finished_at: row.completedAt,
    results: row.tests.map((test) => ({ ordinal: test.ordinal, verdict: test.verdict })),
    hint: row.hint ?? null,
  };
}
