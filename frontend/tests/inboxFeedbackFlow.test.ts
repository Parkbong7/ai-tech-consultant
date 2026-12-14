import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { apiRequest } from "../src/api/client.ts";
import type {
  EmailDraftResult,
  InboxFeedbackRecord,
  InboxFeedbackStatsResponse,
} from "../src/types/api.ts";
import { buildInboxFeedbackPayload } from "../src/utils/inboxHelpers.ts";

const SAMPLE_DRAFT: EmailDraftResult = {
  emailId: "email-007",
  status: "pending_human_approval",
  subject: "Re: Configuring 301 redirects",
  replyBody: "Hi! Open Settings -> 301 Redirects to add rules.",
  citations: [],
  confidence: "high",
  grounded: true,
  requiresHumanApproval: true,
  insufficientEvidence: false,
  provider: "gemini",
  model: "gemini-3.5-flash-lite",
  warnings: [],
};

describe("Inbox Submit Edited Draft Flow & Feedback Payload Builder", () => {
  it("builds EDITED payload with approvedUnchanged=false when edited draft differs from AI draft", () => {
    const result = buildInboxFeedbackPayload({
      emailId: "email-007",
      category: "product_how_to",
      draft: SAMPLE_DRAFT,
      editedDraftText: "Hi! Open Settings -> 301 Redirects and click Save.",
      commentText: "Clarified the final save button.",
      mode: "edited",
    });

    assert.equal(result.ok, true);
    if (!result.ok) return;
    assert.equal(result.textModified, true);
    assert.equal(result.payload.approvedUnchanged, false);
    assert.equal(result.payload.originalDraft, SAMPLE_DRAFT.replyBody);
    assert.equal(result.payload.finalDraft, "Hi! Open Settings -> 301 Redirects and click Save.");
    assert.equal(result.payload.comment, "Clarified the final save button.");
  });

  it("rejects empty edited reply text instead of faking success or approving unchanged", () => {
    const result = buildInboxFeedbackPayload({
      emailId: "email-007",
      category: "product_how_to",
      draft: SAMPLE_DRAFT,
      editedDraftText: "   ",
      commentText: "",
      mode: "edited",
    });

    assert.equal(result.ok, false);
    if (result.ok) return;
    assert.match(result.error, /must not be empty/i);
  });

  it("never triggers approvedUnchanged=true on edited or rejected modes", () => {
    const edited = buildInboxFeedbackPayload({
      emailId: "email-007",
      category: "product_how_to",
      draft: SAMPLE_DRAFT,
      editedDraftText: SAMPLE_DRAFT.replyBody ?? "",
      commentText: "",
      mode: "edited",
    });
    assert.equal(edited.ok, true);
    if (edited.ok) {
      assert.equal(edited.payload.approvedUnchanged, false);
      assert.equal(edited.textModified, false);
    }

    const rejected = buildInboxFeedbackPayload({
      emailId: "email-007",
      category: "product_how_to",
      draft: SAMPLE_DRAFT,
      editedDraftText: "",
      commentText: "Wrong feature referenced.",
      mode: "rejected",
    });
    assert.equal(rejected.ok, true);
    if (rejected.ok) {
      assert.equal(rejected.payload.approvedUnchanged, false);
      assert.match(rejected.payload.finalDraft, /^\[REJECTED BY HUMAN REVIEWER\]/);
    }
  });

  it("posts edited feedback to POST /api/inbox/feedback and refreshes stats via GET /api/inbox/feedback/stats", async () => {
    const originalFetch = globalThis.fetch;
    const requests: Array<{ url: string; method: string; body?: string }> = [];

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      requests.push({ url, method, body: typeof init?.body === "string" ? init.body : undefined });

      if (url.endsWith("/api/inbox/feedback") && method === "POST") {
        const parsed = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        return new Response(
          JSON.stringify({
            feedbackId: "fb-test-001",
            emailId: parsed.emailId,
            category: parsed.category,
            originalDraft: parsed.originalDraft,
            finalDraft: parsed.finalDraft,
            approvedUnchanged: parsed.approvedUnchanged,
            comment: parsed.comment ?? null,
            timestamp: "2026-12-14T04:20:00.000Z",
          }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        );
      }

      return new Response(
        JSON.stringify({
          totalFeedbackCount: 1,
          totalApprovedUnchanged: 0,
          totalEdited: 1,
          overallCorrectionRate: 1,
          autonomyThreshold: 20,
          autoSendEnabled: false,
          categories: {
            product_how_to: {
              category: "product_how_to",
              totalReviewed: 1,
              approvedUnchangedCount: 0,
              editedCount: 1,
              consecutiveUnchangedCount: 0,
              correctionRate: 1,
              recentCorrectionRate: 1,
              qualityTrend: "insufficient_data",
              autonomyEligible: false,
              eligibilityRevokedReason: null,
              autoSendEnabled: false,
            },
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      const built = buildInboxFeedbackPayload({
        emailId: "email-007",
        category: "product_how_to",
        draft: SAMPLE_DRAFT,
        editedDraftText: "Updated draft text for customer.",
        commentText: "Added step 2.",
        mode: "edited",
      });
      assert.equal(built.ok, true);
      if (!built.ok) return;

      const record = await apiRequest<InboxFeedbackRecord>(
        "http://localhost:8002/api/inbox/feedback",
        { method: "POST", body: built.payload },
      );
      assert.equal(record.feedbackId, "fb-test-001");
      assert.equal(record.approvedUnchanged, false);

      const stats = await apiRequest<InboxFeedbackStatsResponse>(
        "http://localhost:8002/api/inbox/feedback/stats",
      );
      assert.equal(stats.autoSendEnabled, false);
      assert.equal(stats.categories?.product_how_to?.consecutiveUnchangedCount, 0);
      assert.equal(stats.categories?.product_how_to?.editedCount, 1);
      assert.equal(requests.length, 2);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
