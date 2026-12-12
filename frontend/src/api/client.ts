const VITE_ENV: Record<string, string | undefined> =
  (import.meta as { env?: Record<string, string | undefined> }).env ?? {};

export const API_URLS = {
  knowledgeBrain: (
    VITE_ENV.VITE_KNOWLEDGE_BRAIN_API_URL ?? "http://localhost:8001"
  ).replace(/\/+$/, ""),
  inboxAgent: (
    VITE_ENV.VITE_INBOX_AGENT_API_URL ?? "http://localhost:8002"
  ).replace(/\/+$/, ""),
  meetingToScope: (
    VITE_ENV.VITE_MEETING_TO_SCOPE_API_URL ?? "http://localhost:8003"
  ).replace(/\/+$/, ""),
};

export class ApiClientError extends Error {
  readonly statusCode?: number;
  readonly isNetworkError: boolean;

  constructor(
    message: string,
    statusCode?: number,
    isNetworkError: boolean = false,
  ) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = statusCode;
    this.isNetworkError = isNetworkError;
  }
}

export interface RequestOptions {
  method?: "GET" | "POST";
  body?: unknown;
  timeoutMs?: number;
}

export async function apiRequest<T>(
  url: string,
  options: RequestOptions = {},
): Promise<T> {
  const { method = "GET", body, timeoutMs = 45_000 } = options;
  const controller = new AbortController();
  const timer = globalThis.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(url, {
      method,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    if (!response.ok) {
      let detail = `HTTP ${response.status} ${response.statusText}`;
      try {
        const errJson = (await response.json()) as { detail?: string; error?: string };
        if (errJson.detail) {
          detail = errJson.detail;
        } else if (errJson.error) {
          detail = errJson.error;
        }
      } catch {
        // Keep HTTP status message when error body is not JSON.
      }
      throw new ApiClientError(detail, response.status, false);
    }

    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiClientError) {
      throw error;
    }
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiClientError(`Request timed out after ${timeoutMs}ms`, undefined, true);
    }
    throw new ApiClientError(
      error instanceof Error
        ? error.message
        : "Unable to connect to backend service.",
      undefined,
      true,
    );
  } finally {
    globalThis.clearTimeout(timer);
  }
}
