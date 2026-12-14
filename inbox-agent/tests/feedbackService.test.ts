import assert from "node:assert/strict";
import fs from "node:fs";
import type http from "node:http";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, it } from "node:test";

import { createInboxServer } from "../src/api/routes.js";
import {
  AUTONOMY_CONSECUTIVE_THRESHOLD,
  FeedbackService,
} from "../src/services/feedbackService.js";
import {
  FeedbackValidationError,
  type FeedbackRecord,
  type FeedbackStatsResponse,
} from "../src/types/feedback.js";

function makeTempFeedbackFile(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "inbox-feedback-"));
  return path.join(dir, "inbox_feedback.json");
}

const activeServers: http.Server[] = [];

afterEach(async () => {
  while (activeServers.length > 0) {
    const server = activeServers.pop()!;
    await new Promise<void>((resolve) => {
      server.close(() => resolve());
    });
  }
});

describe("FeedbackService", () => {
  it("persists approved and edited feedback across service restarts", () => {
    const filePath = makeTempFeedbackFile();
    const writer = new FeedbackService(filePath);

    const approved = writer.recordFeedback({
      emailId: "email-1",
      category: "product_how_to",
      originalDraft: "Go to Developer Hub > 301 Redirects.",
      finalDraft: "Go to Developer Hub > 301 Redirects.",
      comment: "Accurate and concise.",
    });
    assert.equal(approved.approvedUnchanged, true);

    const edited = writer.recordFeedback({
      emailId: "email-2",
      category: "account_billing",
      originalDraft: "We will check your invoice.",
      finalDraft: "We have refunded the duplicate invoice #INV-88412.",
      comment: "Added refund confirmation.",
    });
    assert.equal(edited.approvedUnchanged, false);

    // Simulate process restart with a fresh FeedbackService reading the same disk file
    const reader = new FeedbackService(filePath);
    const history = reader.listFeedback();
    assert.equal(history.length, 2);
    assert.equal(history[0].emailId, "email-1");
    assert.equal(history[1].emailId, "email-2");

    const stats = reader.getStats();
    assert.equal(stats.totalFeedbackCount, 2);
    assert.equal(stats.totalApprovedUnchanged, 1);
    assert.equal(stats.totalEdited, 1);
    assert.equal(stats.overallCorrectionRate, 0.5);
    assert.equal(stats.autoSendEnabled, false);
    assert.equal(stats.autonomyThreshold, AUTONOMY_CONSECUTIVE_THRESHOLD);
  });

  it("grants autonomy eligibility only after 20 consecutive unchanged approvals and never enables auto-send", () => {
    const filePath = makeTempFeedbackFile();
    const service = new FeedbackService(filePath);

    for (let i = 1; i <= 19; i++) {
      service.recordFeedback({
        emailId: `how-to-${i}`,
        category: "product_how_to",
        originalDraft: "Draft reply",
        finalDraft: "Draft reply",
      });
    }

    const beforeThreshold = service.getStats();
    assert.equal(beforeThreshold.categories.product_how_to.consecutiveUnchangedCount, 19);
    assert.equal(beforeThreshold.categories.product_how_to.autonomyEligible, false);
    assert.equal(beforeThreshold.categories.product_how_to.autoSendEnabled, false);

    // 20th consecutive unchanged approval makes the category eligible
    service.recordFeedback({
      emailId: "how-to-20",
      category: "product_how_to",
      originalDraft: "Draft reply",
      finalDraft: "Draft reply",
    });

    const atThreshold = service.getStats();
    assert.equal(atThreshold.categories.product_how_to.consecutiveUnchangedCount, 20);
    assert.equal(atThreshold.categories.product_how_to.autonomyEligible, true);
    assert.equal(atThreshold.categories.product_how_to.eligibilityRevokedReason, null);
    assert.equal(atThreshold.categories.product_how_to.autoSendEnabled, false);
    assert.equal(atThreshold.autoSendEnabled, false);
  });

  it("resets consecutive unchanged count on edited draft and isolates categories", () => {
    const filePath = makeTempFeedbackFile();
    const service = new FeedbackService(filePath);

    // Build 20 unchanged approvals for product_how_to
    for (let i = 1; i <= 20; i++) {
      service.recordFeedback({
        emailId: `p-${i}`,
        category: "product_how_to",
        originalDraft: "Original text",
        finalDraft: "Original text",
      });
    }

    // Submit an edited draft in account_billing -> must NOT affect product_how_to
    service.recordFeedback({
      emailId: "bill-1",
      category: "account_billing",
      originalDraft: "Check billing.",
      finalDraft: "Refund issued by billing specialist.",
    });

    let stats = service.getStats();
    assert.equal(stats.categories.product_how_to.consecutiveUnchangedCount, 20);
    assert.equal(stats.categories.product_how_to.autonomyEligible, true);
    assert.equal(stats.categories.account_billing.consecutiveUnchangedCount, 0);
    assert.equal(stats.categories.account_billing.autonomyEligible, false);
    assert.equal(stats.categories.bug_incident.totalReviewed, 0);
    assert.equal(stats.categories.bug_incident.autonomyEligible, false);

    // Now edit a draft in product_how_to -> streak resets to 0 and eligibility is revoked
    service.recordFeedback({
      emailId: "p-21",
      category: "product_how_to",
      originalDraft: "Wrong step",
      finalDraft: "Corrected step",
      comment: "Wrong menu name in original draft.",
    });

    stats = service.getStats();
    assert.equal(stats.categories.product_how_to.consecutiveUnchangedCount, 0);
    assert.equal(stats.categories.product_how_to.editedCount, 1);
    assert.equal(stats.categories.product_how_to.autonomyEligible, false);
    assert.ok(stats.categories.product_how_to.eligibilityRevokedReason);
  });

  it("revokes eligibility when significant quality decline is detected", () => {
    const filePath = makeTempFeedbackFile();
    // Use a 10-item recent window and 20% decline delta so quality decline triggers deterministically
    const service = new FeedbackService(filePath, {
      consecutiveThreshold: 5,
      recentWindowSize: 10,
      declineDeltaThreshold: 0.2,
    });

    // 10 clean approvals establish high baseline quality and earn eligibility
    for (let i = 1; i <= 10; i++) {
      service.recordFeedback({
        emailId: `clean-${i}`,
        category: "feature_request",
        originalDraft: "Logged feature request.",
        finalDraft: "Logged feature request.",
      });
    }
    assert.equal(service.getStats().categories.feature_request.autonomyEligible, true);

    // Introduce 3 edited drafts followed by 5 clean approvals:
    // streak reaches 5 again, but recent 10-item window has 30% correction rate (declining trend >= 0.2)
    for (let i = 1; i <= 3; i++) {
      service.recordFeedback({
        emailId: `edit-${i}`,
        category: "feature_request",
        originalDraft: "Old",
        finalDraft: "Edited",
      });
    }
    for (let i = 1; i <= 5; i++) {
      service.recordFeedback({
        emailId: `post-${i}`,
        category: "feature_request",
        originalDraft: "Clean",
        finalDraft: "Clean",
      });
    }

    const stats = service.getStats().categories.feature_request;
    assert.equal(stats.consecutiveUnchangedCount, 5);
    assert.equal(stats.qualityTrend, "declining");
    assert.equal(stats.autonomyEligible, false);
    assert.ok(stats.eligibilityRevokedReason?.includes("Quality decline"));
    assert.equal(stats.autoSendEnabled, false);
  });

  it("validates feedback payloads against tampering or missing fields", () => {
    const filePath = makeTempFeedbackFile();
    const service = new FeedbackService(filePath);

    assert.throws(
      () =>
        service.recordFeedback({
          emailId: "e-1",
          category: "product_how_to",
          originalDraft: "Draft A",
          finalDraft: "Draft B (edited)",
          approvedUnchanged: true,
        }),
      FeedbackValidationError,
    );

    assert.throws(
      () =>
        service.recordFeedback({
          emailId: "   ",
          category: "product_how_to",
          originalDraft: "Draft A",
          finalDraft: "Draft A",
        }),
      FeedbackValidationError,
    );
  });
});

describe("Feedback REST API endpoints", () => {
  it("supports POST /api/inbox/feedback and GET /api/inbox/feedback/stats", async () => {
    const filePath = makeTempFeedbackFile();
    const feedbackService = new FeedbackService(filePath);

    const server = createInboxServer({
      knowledgeClient: {
        async health() {
          return {
            status: "ok",
            service: "knowledge-brain",
            llm_provider: "gemini",
            embedding_provider: "sentence-transformers",
            vector_store: { status: "ok", collection: "k", chunk_count: 10, detail: null },
          };
        },
        async search(query) {
          return { query, top_k: 3, total_results: 0, results: [] };
        },
      },
      triageService: {
        async triageEmail() {
          throw new Error("unused");
        },
      },
      draftService: {
        async createDraft() {
          throw new Error("unused");
        },
      },
      feedbackService,
    });
    activeServers.push(server);

    await new Promise<void>((resolve) => {
      server.listen(0, "127.0.0.1", resolve);
    });
    const addr = server.address() as AddressInfo;
    const base = `http://127.0.0.1:${addr.port}`;

    const postRes = await fetch(`${base}/api/inbox/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        emailId: "email-api-1",
        category: "product_how_to",
        originalDraft: "Open Developer Hub > 301 Redirects.",
        finalDraft: "Open Developer Hub > 301 Redirects.",
        comment: "Looks great.",
      }),
    });
    assert.equal(postRes.status, 201);
    const created = (await postRes.json()) as FeedbackRecord;
    assert.equal(created.emailId, "email-api-1");
    assert.equal(created.approvedUnchanged, true);

    const badRes = await fetch(`${base}/api/inbox/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        emailId: "email-api-2",
        category: "invalid_cat",
        originalDraft: "A",
        finalDraft: "A",
      }),
    });
    assert.equal(badRes.status, 400);

    const statsRes = await fetch(`${base}/api/inbox/feedback/stats`);
    assert.equal(statsRes.status, 200);
    const stats = (await statsRes.json()) as FeedbackStatsResponse;
    assert.equal(stats.totalFeedbackCount, 1);
    assert.equal(stats.categories.product_how_to.consecutiveUnchangedCount, 1);
    assert.equal(stats.autoSendEnabled, false);

    // Submitting an edited draft must record approvedUnchanged=false, persist to disk, and reset streak.
    const editedRes = await fetch(`${base}/api/inbox/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        emailId: "email-api-3",
        category: "product_how_to",
        originalDraft: "Open Developer Hub > 301 Redirects.",
        finalDraft: "Open Developer Hub > 301 Redirects and click Save Changes.",
        approvedUnchanged: false,
        comment: "Added missing save step.",
      }),
    });
    assert.equal(editedRes.status, 201);
    const editedRecord = (await editedRes.json()) as FeedbackRecord;
    assert.equal(editedRecord.approvedUnchanged, false);
    assert.equal(editedRecord.comment, "Added missing save step.");

    const updatedStatsRes = await fetch(`${base}/api/inbox/feedback/stats`);
    assert.equal(updatedStatsRes.status, 200);
    const updatedStats = (await updatedStatsRes.json()) as FeedbackStatsResponse;
    assert.equal(updatedStats.totalFeedbackCount, 2);
    assert.equal(updatedStats.totalEdited, 1);
    assert.equal(updatedStats.categories.product_how_to.editedCount, 1);
    assert.equal(updatedStats.categories.product_how_to.consecutiveUnchangedCount, 0);
    assert.equal(updatedStats.autoSendEnabled, false);

    const diskRecords = JSON.parse(fs.readFileSync(filePath, "utf-8")) as FeedbackRecord[];
    assert.equal(diskRecords.length, 2);
    assert.equal(diskRecords[1].approvedUnchanged, false);
  });
});
