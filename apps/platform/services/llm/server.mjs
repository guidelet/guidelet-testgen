import http from "node:http";
import { llmPort } from "../shared/config.mjs";
import { readJson, sendJson } from "../shared/http.mjs";

export function createLlmServer() {
  return http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://${req.headers.host || "localhost"}`);
    if (req.method === "GET" && url.pathname === "/healthz") {
      return sendJson(res, 200, { service: "llm-placeholder", status: "ok" });
    }
    if (req.method === "GET" && url.pathname === "/v1/capabilities") {
      return sendJson(res, 200, {
        enabled: false,
        capabilities: [],
        reason: "LLM workflow chưa được cấu hình",
      });
    }
    if (req.method === "POST" && url.pathname === "/v1/explanations") {
      await readJson(req);
      return sendJson(res, 501, {
        error: {
          code: "FEATURE_DISABLED",
          message: "Tính năng giải thích bằng LLM đang ở trạng thái placeholder",
        },
      });
    }
    return sendJson(res, 404, { error: { code: "NOT_FOUND", message: "Không tìm thấy endpoint" } });
  });
}

if (process.argv[1] && import.meta.filename === process.argv[1]) {
  createLlmServer().listen(llmPort, "127.0.0.1", () => {
    console.log(`LLM placeholder: http://127.0.0.1:${llmPort}`);
  });
}
