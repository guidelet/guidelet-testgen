const UPSTREAM = (process.env.TESTGEN_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (path[0] !== "v1" || !["chats", "generation-jobs", "submissions", "admin-chats"].includes(path[1] || "") ||
      path.some((part) => part === "." || part === ".." || part.includes("/"))) {
    return Response.json({ detail: "Endpoint không khả dụng" }, { status: 404 });
  }
  const source = new URL(request.url);
  const target = `${UPSTREAM}/${path.join("/")}${source.search}`;
  const headers = new Headers();
  if (!process.env.TESTGEN_API_KEY) {
    return Response.json({ detail: "Chưa cấu hình khóa kết nối TestGen" }, { status: 503 });
  }
  const contentType = request.headers.get("content-type");
  const accept = request.headers.get("accept");
  const lastEventId = request.headers.get("last-event-id");
  if (contentType) headers.set("content-type", contentType);
  if (accept) headers.set("accept", accept);
  if (lastEventId) headers.set("last-event-id", lastEventId);
  headers.set("X-API-Key", process.env.TESTGEN_API_KEY);
  const platformPort = Number(process.env.PLATFORM_PORT || 8080);
  if (!Number.isInteger(platformPort) || platformPort < 1 || platformPort > 65535) {
    return Response.json({ detail: "Cấu hình Platform không hợp lệ" }, { status: 503 });
  }
  const account = await fetch(`http://127.0.0.1:${platformPort}/api/v1/auth/me`, {
    headers: { cookie: request.headers.get("cookie") || "" },
    cache: "no-store",
  }).then((response) => response.json()).catch(() => ({ user: null }));
  if (!account.user?.id) {
    return Response.json({ detail: "Bạn cần đăng nhập" }, { status: 401 });
  }
  if (path[1] === "admin-chats") {
    if (account.user.role !== "ADMIN" || request.method !== "GET") {
      return Response.json({ detail: "Chỉ admin được xem dữ liệu này" }, { status: 403 });
    }
    headers.set("X-Product-Role", "ADMIN");
  }
  headers.set("X-Product-User-ID", account.user.id);
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: request.method === "GET" || request.method === "HEAD" ? undefined : await request.arrayBuffer(),
      cache: "no-store",
    });
  } catch {
    return Response.json({ detail: "Không kết nối được TestGen API. Vui lòng thử lại." }, { status: 502 });
  }
  const responseHeaders = new Headers();
  for (const name of ["content-type", "cache-control", "x-accel-buffering"]) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  return new Response(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const POST = proxy;
export const DELETE = proxy;
export const PATCH = proxy;
