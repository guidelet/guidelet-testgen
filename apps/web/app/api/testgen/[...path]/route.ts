const UPSTREAM = (process.env.TESTGEN_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const source = new URL(request.url);
  const target = `${UPSTREAM}/${path.join("/")}${source.search}`;
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  const accept = request.headers.get("accept");
  const lastEventId = request.headers.get("last-event-id");
  if (contentType) headers.set("content-type", contentType);
  if (accept) headers.set("accept", accept);
  if (lastEventId) headers.set("last-event-id", lastEventId);
  if (process.env.TESTGEN_API_KEY) headers.set("X-API-Key", process.env.TESTGEN_API_KEY);
  const upstream = await fetch(target, {
    method: request.method,
    headers,
    body: request.method === "GET" || request.method === "HEAD" ? undefined : request.body,
    // Required by Node fetch when forwarding a streaming request body.
    duplex: "half",
    cache: "no-store",
  } as RequestInit & { duplex: "half" });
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
