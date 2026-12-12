import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { loadEnv } from "../src/config/env.js";
import {
  GeminiProvider,
  type GeminiGenerateParams,
  type GeminiModelsClient,
} from "../src/providers/geminiProvider.js";
import { MockLLMProvider } from "../src/providers/mockProvider.js";
import {
  LLMConfigurationError,
  LLMProviderError,
  LLMTimeoutError,
  UnsupportedLLMProviderError,
} from "../src/providers/modelProvider.js";
import { createLLMProvider } from "../src/providers/providerFactory.js";

describe("GeminiProvider", () => {
  it("throws LLMConfigurationError when GEMINI_API_KEY is missing", async () => {
    const provider = new GeminiProvider({ apiKey: "", modelName: "gemini-3.5-flash-lite" });
    await assert.rejects(
      () => provider.generateDraft("Hello"),
      (err: unknown) =>
        err instanceof LLMConfigurationError && err.message.includes("GEMINI_API_KEY"),
    );
  });

  it("throws LLMProviderError on blank prompt", async () => {
    const provider = new GeminiProvider({
      apiKey: "test-key",
      modelsClient: {
        async generateContent() {
          return { text: "unused" };
        },
      },
    });
    await assert.rejects(() => provider.generateDraft("   "), LLMProviderError);
  });

  it("passes systemInstruction and returns trimmed text from generateDraft", async () => {
    const captured: GeminiGenerateParams[] = [];
    const mockModels: GeminiModelsClient = {
      async generateContent(params) {
        captured.push(params);
        return { text: "  Grounded draft reply.  " };
      },
    };

    const provider = new GeminiProvider({
      apiKey: "test-key",
      modelName: "gemini-3.5-flash-lite",
      modelsClient: mockModels,
    });

    const result = await provider.generateDraft("Draft an email", {
      systemInstruction: "Answer only from retrieved documentation.",
      temperature: 0.1,
    });

    assert.equal(result, "Grounded draft reply.");
    assert.equal(captured.length, 1);
    assert.equal(captured[0].model, "gemini-3.5-flash-lite");
    assert.equal(captured[0].contents, "Draft an email");
    assert.equal(
      captured[0].config?.systemInstruction,
      "Answer only from retrieved documentation.",
    );
    assert.equal(captured[0].config?.temperature, 0.1);
  });

  it("requests JSON mode and parses structured output in generateJson", async () => {
    const captured: GeminiGenerateParams[] = [];
    const mockModels: GeminiModelsClient = {
      async generateContent(params) {
        captured.push(params);
        return {
          text: '```json\n{"category":"support","priority":"high"}\n```',
        };
      },
    };

    const provider = new GeminiProvider({
      apiKey: "test-key",
      modelName: "gemini-3.5-flash-lite",
      modelsClient: mockModels,
    });

    const schema = {
      type: "object",
      properties: { category: { type: "string" }, priority: { type: "string" } },
      required: ["category", "priority"],
    };

    const parsed = await provider.generateJson<{ category: string; priority: string }>(
      "Classify this email",
      { systemInstruction: "Return JSON only.", responseJsonSchema: schema },
    );

    assert.deepEqual(parsed, { category: "support", priority: "high" });
    assert.equal(captured[0].config?.responseMimeType, "application/json");
    assert.deepEqual(captured[0].config?.responseJsonSchema, schema);
  });

  it("throws LLMProviderError on empty or invalid JSON responses", async () => {
    const emptyProvider = new GeminiProvider({
      apiKey: "test-key",
      modelsClient: {
        async generateContent() {
          return { text: "   " };
        },
      },
    });
    await assert.rejects(() => emptyProvider.generateDraft("Test"), LLMProviderError);

    const badJsonProvider = new GeminiProvider({
      apiKey: "test-key",
      modelsClient: {
        async generateContent() {
          return { text: "not valid json {" };
        },
      },
    });
    await assert.rejects(
      () => badJsonProvider.generateJson("Test"),
      (err: unknown) => err instanceof LLMProviderError && err.message.includes("invalid JSON"),
    );
  });

  it("sanitizes secrets on SDK failures and throws LLMTimeoutError on timeouts", async () => {
    const secret = "secret-gemini-key-xyz";
    const failingProvider = new GeminiProvider({
      apiKey: secret,
      modelsClient: {
        async generateContent() {
          throw new Error(`Upstream failed with key=${secret}`);
        },
      },
    });

    await assert.rejects(
      () => failingProvider.generateDraft("Test"),
      (err: unknown) =>
        err instanceof LLMProviderError &&
        !err.message.includes(secret) &&
        err.message.includes("[REDACTED]"),
    );

    const slowProvider = new GeminiProvider({
      apiKey: "test-key",
      defaultTimeoutMs: 25,
      modelsClient: {
        generateContent({ config }) {
          return new Promise((_resolve, reject) => {
            config?.abortSignal?.addEventListener("abort", () => {
              const abortErr = new Error("Aborted");
              abortErr.name = "AbortError";
              reject(abortErr);
            });
          });
        },
      },
    });

    await assert.rejects(
      () => slowProvider.generateDraft("Slow prompt"),
      (err: unknown) =>
        err instanceof LLMTimeoutError && err.message.includes("timed out after 25ms"),
    );
  });
});

describe("createLLMProvider factory & MockLLMProvider", () => {
  it("selects mock or gemini and rejects unimplemented claude explicitly", () => {
    const mockProvider = createLLMProvider(loadEnv({ LLM_PROVIDER: "mock" }, { loadRootDotEnv: false }));
    assert.ok(mockProvider instanceof MockLLMProvider);
    assert.equal(mockProvider.providerName, "mock");

    const geminiProvider = createLLMProvider(
      loadEnv({ LLM_PROVIDER: "gemini", GEMINI_API_KEY: "abc" }, { loadRootDotEnv: false }),
    );
    assert.ok(geminiProvider instanceof GeminiProvider);
    assert.equal(geminiProvider.providerName, "gemini");
    assert.equal(geminiProvider.modelName, "gemini-3.5-flash-lite");

    assert.throws(
      () => createLLMProvider(loadEnv({ LLM_PROVIDER: "claude" }, { loadRootDotEnv: false })),
      (err: unknown) =>
        err instanceof UnsupportedLLMProviderError && err.message.includes("claude"),
    );
  });

  it("keeps MockLLMProvider backwards compatible", async () => {
    const mock = new MockLLMProvider();
    assert.equal(await mock.generateDraft("hello"), "[mock-draft] hello");

    const jsonMock = new MockLLMProvider({ fixedResponse: '{"ok":true}' });
    assert.deepEqual(await jsonMock.generateJson<{ ok: boolean }>("ignored"), { ok: true });
  });
});
