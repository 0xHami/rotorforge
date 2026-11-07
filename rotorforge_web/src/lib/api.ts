// Fetch wrapper for the Rotorforge API (docs/SERVICE.md). Same origin: the pages are served by the API.
// Non-2xx responses become ApiError with the status and the JSON `detail` (FastAPI's shape) so islands
// can show the engine's own words (422 validation errors, 409 version conflicts, 404s).

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, detail: unknown, message?: string) {
    super(message ?? `API ${status}: ${describeDetail(detail)}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/** One line for an error detail: FastAPI 422 lists, plain strings, or anything else as JSON. */
export function describeDetail(detail: unknown): string {
  if (detail == null) return "request failed";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((e) => {
        if (e && typeof e === "object" && "msg" in e) {
          const loc = Array.isArray((e as { loc?: unknown[] }).loc) ? (e as { loc: unknown[] }).loc.filter((p) => p !== "body").join(".") : "";
          return loc ? `${loc}: ${(e as { msg: string }).msg}` : (e as { msg: string }).msg;
        }
        return JSON.stringify(e);
      })
      .join("; ");
  }
  return JSON.stringify(detail);
}

export type Query = Record<string, string | number | boolean | null | undefined>;

function withQuery(path: string, params?: Query): string {
  if (!params) return path;
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `${path}${path.includes("?") ? "&" : "?"}${s}` : path;
}

async function parseError(res: Response): Promise<ApiError> {
  let detail: unknown;
  try {
    const data = await res.json();
    detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : data;
  } catch {
    detail = await res.text().catch(() => res.statusText);
  }
  return new ApiError(res.status, detail);
}

async function request<T>(method: string, path: string, body?: unknown, params?: Query, headers?: Record<string, string>): Promise<T> {
  const res = await fetch(withQuery(path, params), {
    method,
    headers: { Accept: "application/json", ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...(headers ?? {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get<T>(path: string, params?: Query): Promise<T> {
    return request<T>("GET", path, undefined, params);
  },
  post<T>(path: string, body: unknown, params?: Query, headers?: Record<string, string>): Promise<T> {
    return request<T>("POST", path, body, params, headers);
  },
  put<T>(path: string, body: unknown, params?: Query): Promise<T> {
    return request<T>("PUT", path, body, params);
  },
  delete<T>(path: string, params?: Query): Promise<T> {
    return request<T>("DELETE", path, undefined, params);
  },
  /** A text or HTML body (the build guide). */
  async text(path: string, params?: Query): Promise<string> {
    const res = await fetch(withQuery(path, params));
    if (!res.ok) throw await parseError(res);
    return res.text();
  },
};

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return describeDetail(e.detail);
  if (e instanceof Error) return e.message;
  return String(e);
}
