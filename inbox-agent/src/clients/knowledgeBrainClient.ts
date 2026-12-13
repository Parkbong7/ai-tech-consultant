import { env } from "../config/env.js";

export interface VectorStoreStatus {
  status: "ok" | "error";
  collection: string;
  chunk_count: number;
  detail: string | null;
}

export interface KnowledgeHealthResponse {
  status: "ok" | "degraded";
  service: string;
  llm_provider: string;
  embedding_provider: string;
  vector_store: VectorStoreStatus;
}

export interface ChunkImageMetadata {
  image_id: string;
  image_url: string;
  alt_text: string;
  local_path: string | null;
}

export interface RetrievedChunk {
  chunk_id: string;
  article_id: string;
  title: string;
  source_url: string;
  chunk_index: number;
  text: string;
  score: number;
  headings: string[];
  images: ChunkImageMetadata[];
  metadata: Record<string, unknown>;
}

export interface SearchRequest {
  query: string;
  top_k?: number;
}

export interface SearchResponse {
  query: string;
  top_k: number;
  total_results: number;
  results: RetrievedChunk[];
}

export interface SourceCitation {
  chunk_id: string;
  article_id: string;
  title: string;
  source_url: string;
  supporting_excerpt: string;
  relevance_score: number;
}

export interface AskRequest {
  question: string;
  top_k?: number;
}

export interface AskResponse {
  question: string;
  answer: string;
  grounded: boolean;
  insufficient_evidence: boolean;
  provider: string;
  model: string;
  citations: SourceCitation[];
}

export class KnowledgeBrainError extends Error {
  constructor(
    message: string,
    public readonly statusCode?: number,
    public readonly detail?: string,
  ) {
    super(message);
    this.name = "KnowledgeBrainError";
  }
}

export class KnowledgeBrainTimeoutError extends KnowledgeBrainError {
  constructor(message: string) {
    super(message);
    this.name = "KnowledgeBrainTimeoutError";
  }
}

export type FetchLike = typeof fetch;

export interface KnowledgeBrainClientOptions {
  baseUrl?: string;
  timeoutMs?: number;
  healthTimeoutMs?: number;
  fetchFn?: FetchLike;
}

/**
 * Typed HTTP client consuming the Knowledge Brain REST API.
 */
export class KnowledgeBrainClient {
  private readonly baseUrl: string;
  private readonly timeoutMs: number;
  private readonly healthTimeoutMs: number;
  private readonly fetchFn: FetchLike;

  constructor(options: KnowledgeBrainClientOptions | string = {}) {
    if (typeof options === "string") {
      this.baseUrl = options.replace(/\/+$/, "");
      this.timeoutMs = 25_000;
      this.healthTimeoutMs = 3_000;
      this.fetchFn = globalThis.fetch;
    } else {
      this.baseUrl = (options.baseUrl ?? env.knowledgeBrainApiUrl).replace(/\/+$/, "");
      this.timeoutMs = options.timeoutMs ?? 25_000;
      this.healthTimeoutMs = options.healthTimeoutMs ?? Math.min(this.timeoutMs, 3_000);
      this.fetchFn = options.fetchFn ?? globalThis.fetch;
    }
  }

  private async requestJson<TResponse>(
    pathname: string,
    init: { method: "GET" | "POST"; body?: unknown; timeoutMs?: number },
  ): Promise<TResponse> {
    const effectiveTimeoutMs = init.timeoutMs ?? this.timeoutMs;
    const url = `${this.baseUrl}${pathname}`;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      controller.abort(new Error(`Request timed out after ${effectiveTimeoutMs}ms`));
    }, effectiveTimeoutMs);

    try {
      const response = await this.fetchFn(url, {
        method: init.method,
        headers: init.body !== undefined ? { "Content-Type": "application/json" } : undefined,
        body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
        signal: controller.signal,
      });

      const rawText = await response.text();
      if (!response.ok) {
        let detail = rawText || response.statusText;
        try {
          const parsed = JSON.parse(rawText) as { detail?: unknown };
          if (typeof parsed.detail === "string" && parsed.detail.trim()) {
            detail = parsed.detail;
          }
        } catch {
          // Keep rawText fallback when error body is not JSON
        }
        throw new KnowledgeBrainError(
          `Knowledge Brain API error (${response.status}): ${detail}`,
          response.status,
          detail,
        );
      }

      try {
        return JSON.parse(rawText) as TResponse;
      } catch (err) {
        throw new KnowledgeBrainError(
          `Invalid JSON returned by Knowledge Brain (${pathname}): ${
            err instanceof Error ? err.message : String(err)
          }`,
          response.status,
        );
      }
    } catch (err) {
      if (err instanceof KnowledgeBrainError) {
        throw err;
      }
      if (
        controller.signal.aborted ||
        (err instanceof Error && (err.name === "AbortError" || err.name === "TimeoutError"))
      ) {
        throw new KnowledgeBrainTimeoutError(
          `Knowledge Brain request timed out after ${effectiveTimeoutMs}ms (${pathname})`,
        );
      }
      throw new KnowledgeBrainError(
        `Knowledge Brain request failed (${pathname}): ${
          err instanceof Error ? err.message : String(err)
        }`,
      );
    } finally {
      clearTimeout(timer);
    }
  }

  async health(): Promise<KnowledgeHealthResponse> {
    return this.requestJson<KnowledgeHealthResponse>("/api/knowledge/health", {
      method: "GET",
      timeoutMs: this.healthTimeoutMs,
    });
  }

  async search(query: string, topK = 5): Promise<SearchResponse> {
    const cleaned = query.trim();
    if (!cleaned) {
      throw new KnowledgeBrainError("Search query must not be empty.");
    }
    const payload: SearchRequest = { query: cleaned, top_k: topK };
    return this.requestJson<SearchResponse>("/api/knowledge/search", {
      method: "POST",
      body: payload,
    });
  }

  async ask(question: string, topK = 5): Promise<AskResponse> {
    const cleaned = question.trim();
    if (!cleaned) {
      throw new KnowledgeBrainError("Question must not be empty.");
    }
    const payload: AskRequest = { question: cleaned, top_k: topK };
    return this.requestJson<AskResponse>("/api/knowledge/ask", {
      method: "POST",
      body: payload,
    });
  }
}
