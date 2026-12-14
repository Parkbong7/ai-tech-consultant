import fs from "node:fs";
import http from "node:http";

import {
  KnowledgeBrainClient,
  KnowledgeBrainError,
  KnowledgeBrainTimeoutError,
  type KnowledgeHealthResponse,
  type SearchResponse,
} from "../clients/knowledgeBrainClient.js";
import { env } from "../config/env.js";
import {
  LLMConfigurationError,
  LLMProviderError,
  LLMTimeoutError,
  UnsupportedLLMProviderError,
} from "../providers/modelProvider.js";
import { createLLMProvider } from "../providers/providerFactory.js";
import { DraftService } from "../services/draftService.js";
import { FeedbackService } from "../services/feedbackService.js";
import { TriageService, validateEmailMessage } from "../services/triageService.js";
import { DraftValidationError, type EmailDraftResult } from "../types/draft.js";
import type { EmailMessage } from "../types/email.js";
import {
  FeedbackValidationError,
  type FeedbackRecord,
  type FeedbackStatsResponse,
  type FeedbackSubmissionInput,
} from "../types/feedback.js";
import { TriageValidationError, type TriageResult } from "../types/triage.js";

export const DEFAULT_MAX_BODY_BYTES = 64 * 1024;

export interface InboxHealthResponse {
  status: "ok" | "degraded";
  service: "inbox-agent";
  knowledgeBrain: {
    reachable: boolean;
    status: "ok" | "degraded" | "unreachable";
    chunkCount?: number;
  };
}

export interface ProcessEmailResponse {
  emailId: string;
  triage: TriageResult;
  draft: EmailDraftResult;
}

export interface InboxAgentDependencies {
  knowledgeClient: {
    health(): Promise<KnowledgeHealthResponse>;
    search(query: string, topK?: number): Promise<SearchResponse>;
  };
  triageService: {
    triageEmail(email: EmailMessage): Promise<TriageResult>;
  };
  draftService: {
    createDraft(email: EmailMessage, triage: TriageResult): Promise<EmailDraftResult>;
  };
  feedbackService?: {
    recordFeedback(input: FeedbackSubmissionInput): FeedbackRecord;
    getStats(): FeedbackStatsResponse;
  };
  sampleEmailsProvider?: () => unknown[];
  maxBodyBytes?: number;
}

class HttpRequestError extends Error {
  constructor(
    public readonly statusCode: number,
    message: string,
  ) {
    super(message);
    this.name = "HttpRequestError";
  }
}

const ALLOWED_CORS_ORIGINS = new Set(
  (process.env.CORS_ALLOW_ORIGINS ?? "http://localhost:5173,http://127.0.0.1:5173")
    .split(",")
    .map((origin) => origin.trim())
    .filter(Boolean),
);

const ALLOWED_CORS_ORIGIN_REGEX = (() => {
  const raw = (process.env.CORS_ALLOW_ORIGIN_REGEX ?? "").trim();
  if (!raw) return null;
  try {
    return new RegExp(raw);
  } catch {
    return null;
  }
})();

function isOriginAllowed(origin: string | undefined): origin is string {
  if (!origin) return false;
  if (ALLOWED_CORS_ORIGINS.has(origin)) return true;
  return ALLOWED_CORS_ORIGIN_REGEX !== null && ALLOWED_CORS_ORIGIN_REGEX.test(origin);
}

function applyCorsHeaders(req: http.IncomingMessage, res: http.ServerResponse): void {
  const origin = req.headers.origin;
  if (isOriginAllowed(origin)) {
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Vary", "Origin");
  }
  res.setHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");
}

function sendJson(res: http.ServerResponse, statusCode: number, payload: unknown): void {
  res.writeHead(statusCode, { "Content-Type": "application/json" });
  res.end(JSON.stringify(payload));
}

function isJsonContentType(header: string | undefined): boolean {
  if (!header) {
    return false;
  }
  const mime = header.split(";", 1)[0].trim().toLowerCase();
  return mime === "application/json";
}

async function readJsonObject(
  req: http.IncomingMessage,
  maxBodyBytes: number,
): Promise<Record<string, unknown>> {
  if (!isJsonContentType(req.headers["content-type"])) {
    throw new HttpRequestError(415, "Content-Type must be application/json.");
  }

  const contentLengthHeader = req.headers["content-length"];
  if (contentLengthHeader !== undefined) {
    const declaredLength = Number(contentLengthHeader);
    if (Number.isFinite(declaredLength) && declaredLength > maxBodyBytes) {
      throw new HttpRequestError(
        413,
        `Request body exceeds maximum allowed size (${maxBodyBytes} bytes).`,
      );
    }
  }

  const chunks: Buffer[] = [];
  let totalBytes = 0;

  for await (const chunk of req) {
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    totalBytes += buf.length;
    if (totalBytes > maxBodyBytes) {
      throw new HttpRequestError(
        413,
        `Request body exceeds maximum allowed size (${maxBodyBytes} bytes).`,
      );
    }
    chunks.push(buf);
  }

  const rawBody = Buffer.concat(chunks).toString("utf-8").trim();
  if (!rawBody) {
    throw new HttpRequestError(400, "Request body must not be empty.");
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(rawBody);
  } catch {
    throw new HttpRequestError(400, "Invalid JSON request body.");
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new HttpRequestError(400, "Request body must be a JSON object.");
  }

  return parsed as Record<string, unknown>;
}

function handleRouteError(res: http.ServerResponse, err: unknown): void {
  if (err instanceof HttpRequestError) {
    sendJson(res, err.statusCode, { detail: err.message });
    return;
  }
  if (
    err instanceof TriageValidationError ||
    err instanceof DraftValidationError ||
    err instanceof FeedbackValidationError
  ) {
    sendJson(res, 400, { detail: err.message });
    return;
  }
  if (err instanceof KnowledgeBrainTimeoutError) {
    sendJson(res, 504, { detail: "Knowledge Brain request timed out." });
    return;
  }
  if (err instanceof KnowledgeBrainError) {
    const status = err.statusCode !== undefined ? 502 : 503;
    sendJson(res, status, {
      detail:
        status === 503
          ? "Knowledge Brain service is unavailable."
          : "Knowledge Brain returned an upstream error.",
    });
    return;
  }
  if (err instanceof LLMConfigurationError || err instanceof UnsupportedLLMProviderError) {
    sendJson(res, 503, { detail: "LLM provider is unavailable or not configured." });
    return;
  }
  if (err instanceof LLMTimeoutError) {
    sendJson(res, 504, { detail: "LLM request timed out." });
    return;
  }
  if (err instanceof LLMProviderError) {
    sendJson(res, 502, { detail: "LLM provider failed to process the request." });
    return;
  }

  sendJson(res, 500, { detail: "Internal server error." });
}

export function loadDefaultSampleEmails(): unknown[] {
  if (!fs.existsSync(env.sampleEmailsFile)) {
    throw new HttpRequestError(404, "Sample emails dataset is not available.");
  }
  const raw = fs.readFileSync(env.sampleEmailsFile, "utf-8");
  const parsed = JSON.parse(raw) as unknown;
  if (!Array.isArray(parsed)) {
    throw new HttpRequestError(500, "Sample emails dataset has invalid format.");
  }
  return parsed;
}

function createDefaultDependencies(): InboxAgentDependencies {
  const kbTimeoutMs = Number(process.env.KNOWLEDGE_BRAIN_TIMEOUT_MS);
  const knowledgeClient = new KnowledgeBrainClient({
    baseUrl: env.knowledgeBrainApiUrl,
    timeoutMs: Number.isFinite(kbTimeoutMs) && kbTimeoutMs > 0 ? kbTimeoutMs : 45_000,
  });

  let cachedServices:
    | { triage: TriageService; draft: DraftService }
    | undefined;

  const getServices = () => {
    if (!cachedServices) {
      const llm = createLLMProvider(env);
      cachedServices = {
        triage: new TriageService(llm),
        draft: new DraftService(knowledgeClient, llm),
      };
    }
    return cachedServices;
  };

  return {
    knowledgeClient,
    triageService: {
      async triageEmail(email: EmailMessage): Promise<TriageResult> {
        return getServices().triage.triageEmail(email);
      },
    },
    draftService: {
      async createDraft(email: EmailMessage, triage: TriageResult): Promise<EmailDraftResult> {
        return getServices().draft.createDraft(email, triage);
      },
    },
    feedbackService: new FeedbackService(env.inboxFeedbackFile),
    sampleEmailsProvider: loadDefaultSampleEmails,
    maxBodyBytes: DEFAULT_MAX_BODY_BYTES,
  };
}

export function createInboxRouter(
  overrides: Partial<InboxAgentDependencies> = {},
): (req: http.IncomingMessage, res: http.ServerResponse) => Promise<void> {
  const defaults =
    overrides.knowledgeClient &&
    overrides.triageService &&
    overrides.draftService &&
    overrides.feedbackService
      ? undefined
      : createDefaultDependencies();

  const deps: InboxAgentDependencies = {
    knowledgeClient: overrides.knowledgeClient ?? defaults!.knowledgeClient,
    triageService: overrides.triageService ?? defaults!.triageService,
    draftService: overrides.draftService ?? defaults!.draftService,
    feedbackService: overrides.feedbackService ?? defaults!.feedbackService,
    sampleEmailsProvider: overrides.sampleEmailsProvider ?? defaults?.sampleEmailsProvider ?? loadDefaultSampleEmails,
    maxBodyBytes: overrides.maxBodyBytes ?? DEFAULT_MAX_BODY_BYTES,
  };

  return async (req: http.IncomingMessage, res: http.ServerResponse): Promise<void> => {
    applyCorsHeaders(req, res);
    const method = (req.method ?? "GET").toUpperCase();
    if (method === "OPTIONS") {
      res.writeHead(204);
      res.end();
      return;
    }
    const pathname = new URL(req.url ?? "/", "http://localhost").pathname;

    try {
      if (pathname === "/health") {
        if (method !== "GET") {
          sendJson(res, 405, { detail: "Method not allowed." });
          return;
        }
        try {
          const kbHealth = await deps.knowledgeClient.health();
          const healthy = kbHealth.status === "ok";
          const body: InboxHealthResponse = {
            status: healthy ? "ok" : "degraded",
            service: "inbox-agent",
            knowledgeBrain: {
              reachable: true,
              status: kbHealth.status,
              chunkCount: kbHealth.vector_store.chunk_count,
            },
          };
          sendJson(res, 200, body);
        } catch {
          const body: InboxHealthResponse = {
            status: "degraded",
            service: "inbox-agent",
            knowledgeBrain: {
              reachable: false,
              status: "unreachable",
            },
          };
          sendJson(res, 200, body);
        }
        return;
      }

      if (
        pathname === "/api/inbox/triage" ||
        pathname === "/api/inbox/draft" ||
        pathname === "/api/inbox/process"
      ) {
        if (method !== "POST") {
          sendJson(res, 405, { detail: "Method not allowed." });
          return;
        }

        const rawPayload = await readJsonObject(req, deps.maxBodyBytes ?? DEFAULT_MAX_BODY_BYTES);
        const email = validateEmailMessage(rawPayload as unknown as EmailMessage);

        if (pathname === "/api/inbox/triage") {
          const triage = await deps.triageService.triageEmail(email);
          sendJson(res, 200, triage);
          return;
        }

        const triage = await deps.triageService.triageEmail(email);
        const draft = await deps.draftService.createDraft(email, triage);

        if (pathname === "/api/inbox/draft") {
          sendJson(res, 200, draft);
          return;
        }

        const processed: ProcessEmailResponse = {
          emailId: email.id,
          triage,
          draft,
        };
        sendJson(res, 200, processed);
        return;
      }

      if (pathname === "/api/inbox/feedback") {
        if (method !== "POST") {
          sendJson(res, 405, { detail: "Method not allowed." });
          return;
        }
        const rawPayload = await readJsonObject(req, deps.maxBodyBytes ?? DEFAULT_MAX_BODY_BYTES);
        const record = deps.feedbackService!.recordFeedback(
          rawPayload as unknown as FeedbackSubmissionInput,
        );
        sendJson(res, 201, record);
        return;
      }

      if (pathname === "/api/inbox/feedback/stats") {
        if (method !== "GET") {
          sendJson(res, 405, { detail: "Method not allowed." });
          return;
        }
        sendJson(res, 200, deps.feedbackService!.getStats());
        return;
      }

      if (pathname === "/api/inbox/samples") {
        if (method !== "GET") {
          sendJson(res, 405, { detail: "Method not allowed." });
          return;
        }
        const emails = deps.sampleEmailsProvider!();
        sendJson(res, 200, { total: emails.length, emails });
        return;
      }

      sendJson(res, 404, { detail: "Route not found." });
    } catch (err) {
      handleRouteError(res, err);
    }
  };
}

export function createInboxServer(
  overrides: Partial<InboxAgentDependencies> = {},
): http.Server {
  const router = createInboxRouter(overrides);
  return http.createServer((req, res) => {
    void router(req, res);
  });
}
