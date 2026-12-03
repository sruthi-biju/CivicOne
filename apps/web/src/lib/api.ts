/**
 * Fast, bounded-timeout API client respecting CSRF tokens, no-store headers, and graceful degradation.
 * Eliminates long SSR stalls via strict AbortSignal timeouts and IPv4 localhost binding.
 */

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  process.env.CIA_API_INTERNAL_URL ||
  "http://127.0.0.1:8000";

export function readCsrfCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)cia_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

/**
 * Bounded-latency server-side fetch so SSR pages render immediately even if the API is offline or slow.
 */
export async function serverApiFetch<T>(
  path: string,
  timeoutMs = 1000
): Promise<T | null> {
  try {
    const resp = await fetch(`${API_BASE_URL}${path}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!resp.ok) return null;
    return (await resp.json()) as T;
  } catch {
    return null;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  timeoutMs = 6000
): Promise<{ ok: boolean; status: number; data?: T; error?: string; durationMs: number }> {
  const started = typeof performance !== "undefined" ? performance.now() : Date.now();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const method = (options.method || "GET").toUpperCase();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = readCsrfCookie();
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  try {
    const resp = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
      credentials: "include",
      cache: "no-store",
      signal: options.signal ?? AbortSignal.timeout(timeoutMs),
    });
    const text = await resp.text();
    const parsed = text ? JSON.parse(text) : undefined;
    const elapsed = Math.round(
      (typeof performance !== "undefined" ? performance.now() : Date.now()) - started
    );
    if (!resp.ok) {
      const detail =
        typeof parsed?.detail === "string"
          ? parsed.detail
          : parsed?.detail?.message || `HTTP ${resp.status}`;
      return { ok: false, status: resp.status, error: detail, data: parsed, durationMs: elapsed };
    }
    return { ok: true, status: resp.status, data: parsed as T, durationMs: elapsed };
  } catch (err) {
    const elapsed = Math.round(
      (typeof performance !== "undefined" ? performance.now() : Date.now()) - started
    );
    const isTimeout = err instanceof Error && err.name === "TimeoutError";
    return {
      ok: false,
      status: 0,
      error: isTimeout
        ? "Service response exceeded timeout. Official alternatives remain available."
        : err instanceof Error
          ? err.message
          : "Backend service unreachable",
      durationMs: elapsed,
    };
  }
}
