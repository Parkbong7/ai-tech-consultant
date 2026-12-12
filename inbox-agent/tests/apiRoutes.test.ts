import assert from "node:assert/strict";
import type http from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, describe, it } from "node:test";

import {
  createInboxServer,
  type InboxAgentDependencies,
  type InboxHealthResponse,
  type ProcessEmailResponse,
} from "../src/api/routes.js";
import {
  KnowledgeBrainError,
  KnowledgeBrainTimeoutError,
  type KnowledgeHealthResponse,
  type RetrievedChunk,
  type SearchResponse,
} from "../src/clients/knowledgeBrainClient.js";
import {
  LLMConfigurationError,
  LLMProviderError,
  type LLMGenerateOptions,
  type LLMProvider,
} from "../src/providers/modelProvider.js";
import { DraftService } from "../src/services/draftService.js";
import { TriageService } from "../src/services/triageService.js";
import type { EmailDraftResult } from "../src/types/draft.js";
import type { TriageResult } from "../src/types/triage.js";

class StubLLMProvider implements LLMProvider {
  readonly providerName = "stub";
  readonly modelName = "stub-v1";

  constructor(
    private readonly handler: (
      prompt: string,
      options?: Omit<LLMGenerateOptions, "responseMimeType">,
    ) => unknown,
  ) {}

  async generateDraft(prompt: string): Promise<string> {
    return prompt;
  }

  async generateJson<T>(
    prompt: string,
    options?: Omit<LLMGenerateOptions, "responseMimeType">,
  ): Promise<T> {
    return this.handler(prompt, options) as T;
  }
}

function makeChunk(): RetrievedChunk {
  return {
    chunk_id: "f70de92e416580b8:chunk:0002",
    article_id: "f70de92e416580b8",
    title: "301 Redirects",
    source_url:
      "https://support.brilliantdirectories.com/support/solutions/articles/5000682632-301-redirects",
    chunk_index: 2,
    text: "Go to Developer Hub and click Manage Redirects on the 301 Redirect Rules card.",
    score: 0.78,
    headings: ["301 Redirects"],
    images: [],
    metadata: {},
  };
}

function buildDeps(
  options: {
    healthHandler?: () => Promise<KnowledgeHealthResponse>;
    searchHandler?: (query: string) => Promise<SearchResponse>;
    llmHandler?: (prompt: string) => unknown;
    maxBodyBytes?: number;
  } = {},
): InboxAgentDependencies {
  const knowledgeClient = {
    async health(): Promise<KnowledgeHealthResponse> {
      if (options.healthHandler) {
        return options.healthHandler();
      }
      return {
        status: "ok",
        service: "knowledge-brain",
        llm_provider: "gemini",
        embedding_provider: "sentence-transformers",
        vector_store: {
          status: "ok",
          collection: "knowledge_chunks",
          chunk_count: 9729,
          detail: null,
        },
      };
    },
    async search(query: string): Promise<SearchResponse> {
      if (options.searchHandler) {
        return options.searchHandler(query);
      }
      return {
        query,
        top_k: 3,
        total_results: 1,
        results: [makeChunk()],
      };
    },
  };

  const llm = new StubLLMProvider(
    options.llmHandler ??
      ((prompt) => {
        if (prompt.includes("Classify the following customer email")) {
          return {
            category: "product_how_to",
            priority: "medium",
            intent: "Configure 301 redirects.",
            searchQueries: ["301 redirects"],
            isSpam: false,
            isRelevant: true,
            requiresHumanAttention: false,
            escalationReason: null,
          };
        }
        return {
          subject: "Re: 301 Redirects",
          replyBody: "Go to Developer Hub and click Manage Redirects.",
          sufficientEvidence: true,
          confidence: "high",
        };
      }),
  );

  return {
    knowledgeClient,
    triageService: new TriageService(llm),
    draftService: new DraftService(knowledgeClient, llm),
    maxBodyBytes: options.maxBodyBytes,
  };
}

const activeServers: http.Server[] = [];

async function startTestServer(
  deps: Partial<InboxAgentDependencies>,
): Promise<string> {
  const server = createInboxServer(deps);
  activeServers.push(server);
  await new Promise<void>((resolve) => {
    server.listen(0, "127.0.0.1", resolve);
  });
  const addr = server.address() as AddressInfo;
  return `http://127.0.0.1:${addr.port}`;
}

afterEach(async () => {
  while (activeServers.length > 0) {
    const server = activeServers.pop()!;
    await new Promise<void>((resolve) => {
      server.close(() => resolve());
    });
  }
});

describe("Inbox Agent REST API", () => {
  it("reports healthy and degraded Knowledge Brain connectivity on GET /health", async () => {
    const okBase = await startTestServer(buildDeps());
    const okRes = await fetch(`${okBase}/health`);
    assert.equal(okRes.status, 200);
    const okBody = (await okRes.json()) as InboxHealthResponse;
    assert.equal(okBody.status, "ok");
    assert.equal(okBody.knowledgeBrain.reachable, true);
    assert.equal(okBody.knowledgeBrain.chunkCount, 9729);

    const degradedBase = await startTestServer(
      buildDeps({
        healthHandler: async () => {
          throw new KnowledgeBrainError("Connection refused");
        },
      }),
    );
    const degRes = await fetch(`${degradedBase}/health`);
    assert.equal(degRes.status, 200);
    const degBody = (await degRes.json()) as InboxHealthResponse;
    assert.equal(degBody.status, "degraded");
    assert.equal(degBody.knowledgeBrain.reachable, false);
    assert.equal(degBody.knowledgeBrain.status, "unreachable");
  });

  it("handles POST /api/inbox/triage, /draft, and /process end-to-end", async () => {
    const base = await startTestServer(buildDeps());
    const emailPayload = {
      id: "msg-001",
      sender: "user@example.com",
      subject: "301 redirects",
      body: "How do I configure 301 redirects?",
    };

    const triageRes = await fetch(`${base}/api/inbox/triage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(emailPayload),
    });
    assert.equal(triageRes.status, 200);
    const triageBody = (await triageRes.json()) as TriageResult;
    assert.equal(triageBody.category, "product_how_to");
    assert.deepEqual(triageBody.searchQueries, ["301 redirects"]);

    const draftRes = await fetch(`${base}/api/inbox/draft`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(emailPayload),
    });
    assert.equal(draftRes.status, 200);
    const draftBody = (await draftRes.json()) as EmailDraftResult;
    assert.equal(draftBody.status, "pending_human_approval");
    assert.equal(draftBody.requiresHumanApproval, true);
    assert.equal(draftBody.citations.length, 1);
    assert.equal(draftBody.citations[0].title, "301 Redirects");

    const processRes = await fetch(`${base}/api/inbox/process`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(emailPayload),
    });
    assert.equal(processRes.status, 200);
    const processBody = (await processRes.json()) as ProcessEmailResponse;
    assert.equal(processBody.emailId, "msg-001");
    assert.equal(processBody.triage.category, "product_how_to");
    assert.equal(processBody.draft.grounded, true);
  });

  it("skips drafting and skips KB search for spam emails", async () => {
    let kbSearched = false;
    const base = await startTestServer(
      buildDeps({
        searchHandler: async (query) => {
          kbSearched = true;
          return { query, top_k: 3, total_results: 0, results: [] };
        },
        llmHandler: () => ({
          category: "spam",
          priority: "low",
          intent: "Unsolicited SEO backlinks promo.",
          searchQueries: [],
          isSpam: true,
          isRelevant: false,
          requiresHumanAttention: false,
          escalationReason: null,
        }),
      }),
    );

    const res = await fetch(`${base}/api/inbox/process`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: "spam-1",
        sender: "spammer@example.com",
        subject: "Buy links!",
        body: "10,000 backlinks cheap",
      }),
    });

    assert.equal(res.status, 200);
    const body = (await res.json()) as ProcessEmailResponse;
    assert.equal(body.triage.category, "spam");
    assert.equal(body.draft.status, "skipped_spam_or_irrelevant");
    assert.equal(body.draft.replyBody, null);
    assert.equal(kbSearched, false);
  });

  it("validates payloads, Content-Type, body size limits, and routes", async () => {
    const base = await startTestServer(buildDeps({ maxBodyBytes: 200 }));

    // Wrong Content-Type -> 415
    const badType = await fetch(`${base}/api/inbox/triage`, {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body: "hello",
    });
    assert.equal(badType.status, 415);

    // Invalid JSON -> 400
    const badJson = await fetch(`${base}/api/inbox/triage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{bad json",
    });
    assert.equal(badJson.status, 400);

    // Empty email fields -> 400
    const emptyEmail = await fetch(`${base}/api/inbox/triage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: "1", sender: "a@b.com", subject: "", body: "  " }),
    });
    assert.equal(emptyEmail.status, 400);

    // Oversized body -> 413
    const hugeBody = await fetch(`${base}/api/inbox/triage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: "1",
        sender: "a@b.com",
        subject: "Big",
        body: "x".repeat(300),
      }),
    });
    assert.equal(hugeBody.status, 413);

    // Unknown route -> 404, wrong method -> 405
    const notFound = await fetch(`${base}/api/inbox/unknown`);
    assert.equal(notFound.status, 404);
    const badMethod = await fetch(`${base}/api/inbox/triage`, { method: "GET" });
    assert.equal(badMethod.status, 405);
  });

  it("maps upstream Knowledge Brain and LLM failures to safe HTTP errors without leaks", async () => {
    const kbDownBase = await startTestServer(
      buildDeps({
        searchHandler: async () => {
          throw new KnowledgeBrainError("connect ECONNREFUSED 127.0.0.1:8001");
        },
      }),
    );
    const kbDownRes = await fetch(`${kbDownBase}/api/inbox/process`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: "1", sender: "a@b.com", subject: "Help", body: "301?" }),
    });
    assert.equal(kbDownRes.status, 503);
    assert.deepEqual(await kbDownRes.json(), { detail: "Knowledge Brain service is unavailable." });

    const kbTimeoutBase = await startTestServer(
      buildDeps({
        searchHandler: async () => {
          throw new KnowledgeBrainTimeoutError("timed out");
        },
      }),
    );
    const kbTimeoutRes = await fetch(`${kbTimeoutBase}/api/inbox/draft`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: "1", sender: "a@b.com", subject: "Help", body: "301?" }),
    });
    assert.equal(kbTimeoutRes.status, 504);

    const secret = "sk-secret-do-not-leak";
    const llmConfigBase = await startTestServer(
      buildDeps({
        llmHandler: () => {
          throw new LLMConfigurationError(`Missing key near ${secret}`);
        },
      }),
    );
    const llmConfigRes = await fetch(`${llmConfigBase}/api/inbox/triage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: "1", sender: "a@b.com", subject: "Help", body: "301?" }),
    });
    assert.equal(llmConfigRes.status, 503);
    const llmConfigText = await llmConfigRes.text();
    assert.ok(!llmConfigText.includes(secret));

    const internalErrBase = await startTestServer({
      knowledgeClient: buildDeps().knowledgeClient,
      triageService: {
        async triageEmail() {
          throw new Error(`Unexpected stack detail ${secret}`);
        },
      },
      draftService: buildDeps().draftService,
    });
    const internalRes = await fetch(`${internalErrBase}/api/inbox/triage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: "1", sender: "a@b.com", subject: "Help", body: "301?" }),
    });
    assert.equal(internalRes.status, 500);
    assert.deepEqual(await internalRes.json(), { detail: "Internal server error." });

    const llmFailBase = await startTestServer({
      knowledgeClient: buildDeps().knowledgeClient,
      triageService: {
        async triageEmail() {
          throw new LLMProviderError("Upstream error");
        },
      },
      draftService: buildDeps().draftService,
    });
    const llmFailRes = await fetch(`${llmFailBase}/api/inbox/triage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: "1", sender: "a@b.com", subject: "Help", body: "301?" }),
    });
    assert.equal(llmFailRes.status, 502);
  });

  it("serves the 55 sample emails on GET /api/inbox/samples", async () => {
    const base = await startTestServer(buildDeps());
    const res = await fetch(`${base}/api/inbox/samples`);
    assert.equal(res.status, 200);
    const body = (await res.json()) as { total: number; emails: Array<{ id: string }> };
    assert.ok(body.total >= 55);
    assert.equal(body.emails.length, body.total);
    assert.equal(body.emails[0].id, "email-001");

    const badMethod = await fetch(`${base}/api/inbox/samples`, { method: "POST" });
    assert.equal(badMethod.status, 405);
  });
});
