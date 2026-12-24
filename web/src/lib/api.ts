/** Talks to the API over HTTP, or to the same FastAPI application running inside the browser in the static demo. */

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

interface LocalResponse {
  status: number;
  headers: Record<string, string>;
  body: Uint8Array;
}
export type LocalTransport = (
  method: string,
  path: string,
  headers: Record<string, string>,
  body: Uint8Array | null,
) => Promise<LocalResponse>;

declare global {
  interface Window {
    SchemeSetuLocal?: LocalTransport;
    SchemeSetuReady?: Promise<void>;
  }
}

const BASE = "/api/v1";

export async function request(method: string, path: string, body?: unknown, accept?: string): Promise<Response> {
  const headers: Record<string, string> = { "X-SchemeSetu": "1" };
  if (accept) headers.Accept = accept;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (window.SchemeSetuLocal) {
    // Request encodes multipart bodies exactly as a real upload would
    const encoded = payload ? new Request("http://local/", { method: "POST", body: payload, headers }) : null;
    const all = encoded ? Object.fromEntries(encoded.headers) : headers;
    const bytes = encoded ? new Uint8Array(await encoded.arrayBuffer()) : null;
    const r = await window.SchemeSetuLocal(method, BASE + path, all, bytes);
    const empty = r.status === 204 || r.body.length === 0;
    return new Response(empty ? null : (r.body as BufferSource), { status: r.status, headers: r.headers });
  }
  return fetch(BASE + path, { method, headers, body: payload, credentials: "same-origin" });
}

async function fail(res: Response): Promise<never> {
  let message = "";
  try {
    const detail = (await res.json()).detail;
    message = typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : "";
  } catch {
    /* not JSON */
  }
  throw new ApiError(res.status, message || `Request failed (${res.status})`);
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await request(method, path, body);
  } catch {
    throw new ApiError(0, "The server could not be reached. Check your connection and try again.");
  }
  if (!res.ok) await fail(res);
  return (await res.json()) as T;
}

export const get = <T,>(path: string) => api<T>("GET", path);
export const post = <T,>(path: string, body: unknown = {}) => api<T>("POST", path, body);
export const put = <T,>(path: string, body: unknown) => api<T>("PUT", path, body);
export const patch = <T,>(path: string, body: unknown) => api<T>("PATCH", path, body);
export const del = <T,>(path: string) => api<T>("DELETE", path);

/** Reads server-sent events and hands each decoded payload to `onEvent`. */
export async function stream(path: string, body: unknown, onEvent: (event: any) => void): Promise<void> {
  const res = await request("POST", path, body, "text/event-stream");
  if (!res.ok || !res.body) await fail(res);
  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      const data = part.split("\n").find((l) => l.startsWith("data: "));
      if (data) onEvent(JSON.parse(data.slice(6)));
    }
    if (done) return;
  }
}
