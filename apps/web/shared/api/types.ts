export type ChatStatus =
  | "statement_ready" | "generation_queued" | "generating" | "certifying"
  | "ready" | "degraded_ready" | "failed" | "canceled";

export type ProblemVersion = {
  id: string;
  problem_id: string;
  statement: string;
  statement_sha256: string;
  created_at: string;
};

export type Chat = {
  id: string;
  title: string;
  status: ChatStatus;
  problem_version: ProblemVersion;
  generation_job_id: string | null;
  active_suite_id: string | null;
  submission_enabled: boolean;
  submission_block_reason: string | null;
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
  deleted_at?: string | null;
  messages?: ChatMessage[];
};

export type ChatMessage = {
  id: string;
  chat_id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
};

export type GenerationJob = {
  id: string;
  chat_id: string | null;
  problem_version_id: string | null;
  status: "queued" | "running" | "succeeded" | "failed" | "canceled";
  stage: string;
  completed_units: number;
  total_units: number;
  percent: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
};

export type ProgressEvent = {
  job_id: string;
  sequence: number;
  type: string;
  stage: string;
  completed_units: number;
  total_units: number;
  percent: number;
  message: string;
  timestamp: string;
};

export type CreateChatPayload = {
  problem_id: string;
  statement: string;
  title?: string;
  generate_testcases?: boolean;
};

export type SubmissionLanguage = "python3" | "cpp20" | "c" | "java";

export type Submission = {
  id: string;
  chat_id: string;
  suite_id: string;
  language: SubmissionLanguage;
  source_sha256: string;
  status: "queued" | "running" | "completed";
  verdict: "AC" | "WA" | "CE" | "RE" | "TLE" | "MLE" | "INFRA" | null;
  passed_cases: number;
  total_cases: number;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  results: { ordinal: number; verdict: string }[];
  hint?: { status: string; level: number | null; text: string | null } | null;
};
