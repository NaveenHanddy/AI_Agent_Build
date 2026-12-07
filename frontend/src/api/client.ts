/**
 * Fetch wrapper for the Django API: same-origin session cookie, CSRF header on every
 * write, and {"error": {"code", "message"}} responses turned into ApiError.
 */

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

type Method = "GET" | "POST" | "PATCH" | "DELETE";

let unauthorizedHandler: (() => void) | null = null;

/** Called when a request (other than the auth endpoints) returns 401: the session ended. */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function getCookie(name: string): string | null {
  for (const part of document.cookie.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) return decodeURIComponent(rest.join("="));
  }
  return null;
}

/** Make sure the csrftoken cookie exists. `force` fetches a new one (after login or register). */
export async function ensureCsrf(force = false): Promise<void> {
  if (force || !getCookie("csrftoken")) {
    await fetch("/api/auth/csrf", { credentials: "same-origin" });
  }
}

export async function send<T>(method: Method, path: string, body?: unknown): Promise<{ status: number; data: T }> {
  const unsafe = method !== "GET";
  if (unsafe) await ensureCsrf();

  const headers: Record<string, string> = { Accept: "application/json" };
  // FormData (file uploads) sets its own multipart Content-Type with the boundary.
  const isForm = body instanceof FormData;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (unsafe) headers["X-CSRFToken"] = getCookie("csrftoken") ?? "";

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network_error", "Could not reach the server. Check your connection and try again.");
  }

  if (response.status === 204) return { status: 204, data: undefined as T };

  let data: unknown = null;
  let isJson = true;
  try {
    data = await response.json();
  } catch {
    isJson = false;
  }

  const error = (data as { error?: { code?: string; message?: string } } | null)?.error;
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/")) unauthorizedHandler?.();
    if (error?.message) throw new ApiError(response.status, error.code ?? "error", error.message);
    if (response.status === 413) throw new ApiError(413, "too_large", "The file is too large.");
    throw unexpected(response.status);
  }
  // Every API answer is JSON. Anything else (an HTML page, a redirect to a login form) comes
  // from some other program, such as another app holding the API's port.
  if (!isJson) throw unexpected(response.status);
  return { status: response.status, data: data as T };
}

/** A response that isn't the platform API's: the frontend is talking to the wrong program, or the API is down. */
function unexpected(status: number): ApiError {
  return new ApiError(
    status,
    "unexpected_response",
    `The API server didn't answer as expected (HTTP ${status}). See Troubleshooting in docs/SETUP.md.`,
  );
}

export async function request<T>(method: Method, path: string, body?: unknown): Promise<T> {
  return (await send<T>(method, path, body)).data;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return "Something went wrong. Please try again.";
}
