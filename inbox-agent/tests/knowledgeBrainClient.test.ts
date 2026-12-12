import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";

import {
  KnowledgeBrainClient,
  KnowledgeBrainError,
  KnowledgeBrainTimeoutError,
  type AskResponse,
  type FetchLike,
  type KnowledgeHealthResponse,
  type SearchResponse,
} from "../src/clients/knowledgeBrainClient.js";
import { DEFAULT_GEMINI_MODEL, loadDotEnvFile, loadEnv } from "../src/config/env.js";

describe("env configuration", () => {
  it("supports mock, gemini, and claude with gemini defaults", () => {
    const defaultEnv = loadEnv({}, { loadRootDotEnv: false });
    assert.equal(defaultEnv.port, 8002);
    assert.equal(defaultEnv.knowledgeBrainApiUrl, "http://localhost:8001");
    assert.equal(defaultEnv.llmProvider, "gemini");
    assert.equal(defaultEnv.geminiModel, DEFAULT_GEMINI_MODEL);

    const claudeEnv = loadEnv(
      { LLM_PROVIDER: "claude", INBOX_AGENT_PORT: "8010" },
      { loadRootDotEnv: false },
    );
    assert.equal(claudeEnv.llmProvider, "claude");
    assert.equal(claudeEnv.port, 8010);

    const mockEnv = loadEnv({ LLM_PROVIDER: "mock" }, { loadRootDotEnv: false });
    assert.equal(mockEnv.llmProvider, "mock");
  });

  it("loads root .env without overwriting existing variables", () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "inbox-env-"));
    const envPath = path.join(tmpDir, ".env");
    fs.writeFileSync(
      envPath,
      [
        "# sample env",
        "LLM_PROVIDER=gemini",
        'GEMINI_MODEL="gemini-3.5-flash-lite"',
        "KNOWLEDGE_BRAIN_API_URL=http://127.0.0.1:8001",
      ].join("\n"),
      "utf-8",
    );

    const target: Record<string, string | undefined> = { LLM_PROVIDER: "mock" };
    const loaded = loadDotEnvFile(envPath, target);
    assert.equal(loaded, true);
    assert.equal(target.LLM_PROVIDER, "mock");
    assert.equal(target.GEMINI_MODEL, "gemini-3.5-flash-lite");
    assert.equal(target.KNOWLEDGE_BRAIN_API_URL, "http://127.0.0.1:8001");
  });
});

describe("KnowledgeBrainClient", () => {
  it("fetches health from /api/knowledge/health", async () => {
    const expected: KnowledgeHealthResponse = {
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

    const calls: Array<{ url: string; method?: string }> = [];
    const mockFetch: FetchLike = async (input, init) => {
      calls.push({ url: String(input), method: init?.method });
      return new Response(JSON.stringify(expected), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    };

    const client = new KnowledgeBrainClient({
      baseUrl: "http://localhost:8001/",
      fetchFn: mockFetch,
    });
    const res = await client.health();

    assert.deepEqual(res, expected);
    assert.deepEqual(calls, [{ url: "http://localhost:8001/api/knowledge/health", method: "GET" }]);
  });

  it("posts search query and top_k to /api/knowledge/search", async () => {
    const expected: SearchResponse = {
      query: "301 redirects",
      top_k: 3,
      total_results: 1,
      results: [
        {
          chunk_id: "f70de92e416580b8:chunk:0000",
          article_id: "f70de92e416580b8",
          title: "301 Redirects",
          source_url:
            "https://support.brilliantdirectories.com/support/solutions/articles/5000682632-301-redirects",
          chunk_index: 0,
          text: "Navigate to Developer Hub > 301 Redirects.",
          score: 0.81,
          headings: ["301 Redirects"],
          images: [],
          metadata: { version: 1 },
        },
      ],
    };

    let capturedBody: string | undefined;
    let capturedUrl = "";
    const mockFetch: FetchLike = async (input, init) => {
      capturedUrl = String(input);
      capturedBody = String(init?.body);
      return new Response(JSON.stringify(expected), { status: 200 });
    };

    const client = new KnowledgeBrainClient({
      baseUrl: "http://localhost:8001",
      fetchFn: mockFetch,
    });
    const res = await client.search("301 redirects", 3);

    assert.equal(capturedUrl, "http://localhost:8001/api/knowledge/search");
    assert.deepEqual(JSON.parse(capturedBody!), { query: "301 redirects", top_k: 3 });
    assert.deepEqual(res, expected);
  });

  it("posts question and top_k to /api/knowledge/ask", async () => {
    const expected: AskResponse = {
      question: "How do I add custom CSS?",
      answer: "Open Settings >> Design Settings -> Custom CSS / HEAD [1].",
      grounded: true,
      insufficient_evidence: false,
      provider: "gemini",
      model: "gemini-3.5-flash-lite",
      citations: [
        {
          chunk_id: "e9feb0709c941bb4:chunk:0000",
          article_id: "e9feb0709c941bb4",
          title: "How to Override and Edit Default CSS stylesheets",
          source_url:
            "https://support.brilliantdirectories.com/support/solutions/articles/5000559709-how-to-override-and-edit-default-css-stylesheets",
          supporting_excerpt: "Go to Settings >> Design Settings...",
          relevance_score: 0.7,
        },
      ],
    };

    let capturedBody: string | undefined;
    let capturedUrl = "";
    const mockFetch: FetchLike = async (input, init) => {
      capturedUrl = String(input);
      capturedBody = String(init?.body);
      return new Response(JSON.stringify(expected), { status: 200 });
    };

    const client = new KnowledgeBrainClient({
      baseUrl: "http://localhost:8001",
      fetchFn: mockFetch,
    });
    const res = await client.ask("How do I add custom CSS?", 4);

    assert.equal(capturedUrl, "http://localhost:8001/api/knowledge/ask");
    assert.deepEqual(JSON.parse(capturedBody!), {
      question: "How do I add custom CSS?",
      top_k: 4,
    });
    assert.deepEqual(res, expected);
  });

  it("throws KnowledgeBrainError with FastAPI detail on HTTP errors", async () => {
    const mockFetch: FetchLike = async () =>
      new Response(JSON.stringify({ detail: "Gemini generation failed (TimeoutError)" }), {
        status: 502,
      });

    const client = new KnowledgeBrainClient({
      baseUrl: "http://localhost:8001",
      fetchFn: mockFetch,
    });

    await assert.rejects(
      () => client.ask("Where is CSS?"),
      (err: unknown) =>
        err instanceof KnowledgeBrainError &&
        err.statusCode === 502 &&
        err.detail === "Gemini generation failed (TimeoutError)" &&
        err.message.includes("502"),
    );

    await assert.rejects(() => client.search("   "), KnowledgeBrainError);
    await assert.rejects(() => client.ask(""), KnowledgeBrainError);
  });

  it("throws KnowledgeBrainTimeoutError when request exceeds timeoutMs", async () => {
    const slowFetch: FetchLike = (_input, init) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          const abortErr = new Error("Aborted");
          abortErr.name = "AbortError";
          reject(abortErr);
        });
      });

    const client = new KnowledgeBrainClient({
      baseUrl: "http://localhost:8001",
      timeoutMs: 25,
      fetchFn: slowFetch,
    });

    await assert.rejects(
      () => client.health(),
      (err: unknown) =>
        err instanceof KnowledgeBrainTimeoutError && err.message.includes("timed out after 25ms"),
    );
  });
});
