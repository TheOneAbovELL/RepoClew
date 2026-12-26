export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly field?: string) {
    super(message);
    this.name = "ApiError";
  }
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function url(path: string, query?: Query): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return `/api${path}${s ? `?${s}` : ""}`;
}

let signedOut = () => {};
/** Called when the server no longer knows who is asking, whichever request found out. */
export const onSignedOut = (f: () => void) => { signedOut = f; };

export async function readError(res: Response): Promise<ApiError> {
  if (res.status === 401 && !res.url.endsWith("/api/me")) signedOut();
  let detail = "", field: string | undefined;
  try {
    const body = (await res.json()) as { detail?: unknown; errors?: { field?: string }[] };
    if (typeof body.detail === "string") detail = body.detail;
    field = body.errors?.[0]?.field;
  } catch {
    // Not JSON: a proxy answered instead of the API.
  }
  if (!detail) detail = res.status >= 500 ? "The server did not answer properly. Check that RepoWeave is running." : `The request failed (${res.status}).`;
  return new ApiError(detail, res.status, field);
}

async function send<T>(method: string, path: string, query?: Query, body?: unknown, signal?: AbortSignal, tries = 4): Promise<T> {
  const form = body instanceof FormData;
  let res: Response;
  try {
    res = await fetch(url(path, query), {
      method, signal, credentials: "same-origin",
      headers: { ...(method === "GET" ? {} : { "X-RepoWeave": "1" }), ...(body !== undefined && !form ? { "Content-Type": "application/json" } : {}) },
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError("RepoWeave could not be reached. Check your connection, then try again.", 0);
  }
  // The server refuses a few parallel requests of one kind for a moment. It did nothing yet, so asking again is safe.
  const wait = Number(res.headers.get("Retry-After"));
  if (res.status === 429 && tries > 1 && wait > 0 && wait <= 5) {
    await new Promise((r) => setTimeout(r, wait * 1000 + Math.random() * 300));
    signal?.throwIfAborted();
    return send(method, path, query, body, signal, tries - 1);
  }
  if (!res.ok) throw await readError(res);
  if (res.status === 204) return undefined as T;
  try {
    return (await res.json()) as T;
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError("The answer did not arrive in full. Try again.", 0);
  }
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => send<T>("GET", path, query, undefined, signal),
  post: <T>(path: string, body?: unknown, query?: Query, signal?: AbortSignal) => send<T>("POST", path, query, body, signal),
  put: <T>(path: string, body?: unknown) => send<T>("PUT", path, undefined, body),
  patch: <T>(path: string, body?: unknown) => send<T>("PATCH", path, undefined, body),
  del: (path: string) => send<void>("DELETE", path),
};

/** Upload with progress, which fetch cannot report. */
export function upload<T>(path: string, form: FormData, onProgress: (share: number) => void, signal?: AbortSignal): Promise<T> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Stopped", "AbortError"));
    const x = new XMLHttpRequest();
    x.open("POST", url(path));
    x.setRequestHeader("X-RepoWeave", "1");
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    x.onload = () => {
      const good = x.status >= 200 && x.status < 300;
      let detail = good ? "The upload arrived, but the answer could not be read. Look at your projects before you send it again." : `The upload failed (${x.status}).`;
      try {
        const body = JSON.parse(x.responseText) as { detail?: unknown };
        if (good) return resolve(body as T);
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        // Not JSON: a proxy answered. Keep the plain message.
      }
      if (x.status === 401) signedOut();
      reject(new ApiError(detail, x.status));
    };
    x.onerror = () => reject(new ApiError("The upload was interrupted. Check your connection, then try again.", 0));
    x.onabort = () => reject(new DOMException("Stopped", "AbortError"));
    signal?.addEventListener("abort", () => x.abort());
    x.send(form);
  });
}

export const message = (e: unknown): string => (e instanceof Error ? e.message : "Something went wrong.");
export const isMissing = (e: unknown): boolean => e instanceof ApiError && e.status === 404;
