interface PagesContext {
  request: Request;
  env: {
    BACKEND_ORIGIN: string;
    RIFA_PROXY_SECRET: string;
  };
}

export async function onRequest({ request, env }: PagesContext): Promise<Response> {
  let upstream: URL;

  try {
    upstream = new URL(env.BACKEND_ORIGIN);
  } catch {
    return new Response("BACKEND_ORIGIN is not configured correctly.", { status: 500 });
  }

  if (upstream.protocol !== "https:" && upstream.hostname !== "localhost") {
    return new Response("The backend must use HTTPS.", { status: 500 });
  }

  const incoming = new URL(request.url);
  const target = new URL(incoming.pathname + incoming.search, upstream);

  const headers = new Headers(request.headers);
  headers.set("X-Rifa-Proxy-Secret", env.RIFA_PROXY_SECRET);

  return fetch(
    new Request(target, {
      method: request.method,
      headers,
      body: request.method === "GET" || request.method === "HEAD"
        ? undefined
        : request.body,
      redirect: request.redirect,
    })
  );
}
