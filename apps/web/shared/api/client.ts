import type { Chat, CreateChatPayload, GenerationJob, Submission } from "./types";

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
  if (!response.ok) {
    const payload = await response.json().catch(() => ({})) as { detail?: string };
    throw new Error(payload.detail || `API ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export const productApi = {
  listChats: (limit = 20) => request<Chat[]>(`/v1/chats?limit=${limit}`),
  getChat: (chatId: string) => request<Chat>(`/v1/chats/${chatId}`),
  createChat: (payload: CreateChatPayload) => request<Chat>("/v1/chats", {
    method: "POST",
    body: JSON.stringify({ generate_testcases: true, ...payload }),
  }),
  startChat: (message: string) => request<Chat>("/v1/chats/from-message", {
    method: "POST",
    body: JSON.stringify({ message, generate_testcases: true }),
  }),
  getGenerationJob: (jobId: string) => request<GenerationJob>(`/v1/generation-jobs/${jobId}`),
  cancelGeneration: (jobId: string) => request<GenerationJob>(`/v1/generation-jobs/${jobId}`, {
    method: "DELETE",
  }),
  submitCode: (chatId: string, language: "python3" | "cpp20", source: string) =>
    request<Submission>(`/v1/chats/${chatId}/submissions`, {
      method: "POST",
      body: JSON.stringify({ language, source }),
    }),
  getSubmission: (submissionId: string) =>
    request<Submission>(`/v1/submissions/${submissionId}`),
};
