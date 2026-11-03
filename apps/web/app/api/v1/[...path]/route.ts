const PLATFORM = `http://127.0.0.1:${process.env.PLATFORM_PORT || "8080"}`;

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (!path.length || path.some((part) => part === "." || part === ".." || part.includes("/"))) {
    return Response.json({ error: { message: "Endpoint không khả dụng" } }, { status: 404 });
  }
  const url = new URL(request.url);
  const headers = new Headers();
  for (const name of ["content-type", "accept", "cookie"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  let upstream: Response;
  try {
    upstream = await fetch(`${PLATFORM}/api/v1/${path.join("/")}${url.search}`, {
      method: request.method,
      headers,
      body: request.method === "GET" || request.method === "HEAD" ? undefined : await request.arrayBuffer(),
      cache: "no-store",
    });
  } catch {
    return Response.json({ error: { message: "Không kết nối được dịch vụ tài khoản. Vui lòng thử lại." } }, { status: 502 });
  }
  const responseHeaders = new Headers();
  for (const name of ["content-type", "cache-control", "content-disposition", "set-cookie"]) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  const body = await upstream.text();
  if (upstream.status !== 204 && !body.trim()) {
    return Response.json({ error: { message: "Dịch vụ tài khoản trả về dữ liệu rỗng. Vui lòng thử lại." } }, { status: 502 });
  }
  return new Response(body || null, { status: upstream.status, headers: responseHeaders });
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
