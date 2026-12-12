import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ApiClientError, apiRequest } from "../src/api/client.ts";

describe("Frontend API Client Contract", () => {
  it("parses valid JSON responses cleanly", async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ total: 55, emails: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })) as typeof fetch;

    try {
      const data = await apiRequest<{ total: number; emails: unknown[] }>(
        "http://localhost:8002/api/inbox/samples",
      );
      assert.equal(data.total, 55);
      assert.deepEqual(data.emails, []);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it("extracts detail error messages from backend non-2xx responses", async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ detail: "Original proposal missing" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      })) as typeof fetch;

    try {
      await assert.rejects(
        () => apiRequest("http://localhost:8003/api/scope/proposals"),
        (err: unknown) => {
          assert.ok(err instanceof ApiClientError);
          assert.equal(err.statusCode, 404);
          assert.equal(err.message, "Original proposal missing");
          return true;
        },
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
