export function sendJson(res, status, body) {
  const payload = status === 204 ? "" : JSON.stringify(body);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": Buffer.byteLength(payload),
    "cache-control": "no-store",
    "access-control-allow-origin": res.getHeader("access-control-allow-origin") || "*",
    "access-control-allow-headers": "content-type, x-admin-key",
    "access-control-allow-methods": "GET,POST,PATCH,DELETE,OPTIONS",
    "access-control-allow-credentials": "true",
  });
  res.end(payload);
}

export async function readBuffer(req, limit = 256 * 1024) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > limit) throw new HttpError(413, "PAYLOAD_TOO_LARGE", `Dữ liệu gửi lên vượt giới hạn ${Math.round(limit / 1024)} KB của thao tác này`);
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

export async function readJson(req, limit = 256 * 1024) {
  const data = await readBuffer(req, limit);
  if (!data.length) return {};
  try {
    return JSON.parse(data.toString("utf8"));
  } catch {
    throw new HttpError(400, "INVALID_JSON", "JSON không hợp lệ");
  }
}

export class HttpError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function handleHttpError(res, error) {
  if (error instanceof HttpError) {
    return sendJson(res, error.status, { error: { code: error.code, message: error.message } });
  }
  console.error(error);
  return sendJson(res, 500, {
    error: { code: "INTERNAL_ERROR", message: "Có lỗi nội bộ xảy ra" },
  });
}
