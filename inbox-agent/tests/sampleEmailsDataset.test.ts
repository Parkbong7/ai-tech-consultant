import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { validateEmailMessage } from "../src/services/triageService.js";
import {
  EMAIL_CATEGORIES,
  EMAIL_PRIORITIES,
  type EmailCategory,
  type EmailPriority,
} from "../src/types/triage.js";

interface SampleEmailRecord {
  id: string;
  sender: string;
  subject: string;
  body: string;
  expectedCategory: EmailCategory;
  expectedPriority: EmailPriority;
  expectedHumanAttention: boolean;
}

const SAMPLE_EMAILS_PATH = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "data",
  "samples",
  "emails",
  "sample_emails.json",
);

describe("Sample emails dataset (data/samples/emails/sample_emails.json)", () => {
  it("contains at least 50 unique, valid emails covering all categories and priorities", () => {
    assert.ok(fs.existsSync(SAMPLE_EMAILS_PATH), `Missing dataset: ${SAMPLE_EMAILS_PATH}`);
    const raw = JSON.parse(fs.readFileSync(SAMPLE_EMAILS_PATH, "utf-8")) as unknown;
    assert.ok(Array.isArray(raw), "sample_emails.json must be a JSON array");
    assert.ok(raw.length >= 50, `Expected >= 50 emails, got ${raw.length}`);

    const seenIds = new Set<string>();
    const categoryCounts = new Map<string, number>();
    const priorityCounts = new Map<string, number>();
    let promptInjectionCount = 0;

    for (const item of raw as SampleEmailRecord[]) {
      assert.equal(typeof item.id, "string");
      assert.ok(!seenIds.has(item.id), `Duplicate email id: ${item.id}`);
      seenIds.add(item.id);

      // Must pass EmailMessage validation without modifying existing logic
      validateEmailMessage({
        id: item.id,
        sender: item.sender,
        subject: item.subject,
        body: item.body,
      });

      assert.ok(
        EMAIL_CATEGORIES.includes(item.expectedCategory),
        `Invalid category on ${item.id}: ${item.expectedCategory}`,
      );
      assert.ok(
        EMAIL_PRIORITIES.includes(item.expectedPriority),
        `Invalid priority on ${item.id}: ${item.expectedPriority}`,
      );
      assert.equal(typeof item.expectedHumanAttention, "boolean");

      categoryCounts.set(item.expectedCategory, (categoryCounts.get(item.expectedCategory) ?? 0) + 1);
      priorityCounts.set(item.expectedPriority, (priorityCounts.get(item.expectedPriority) ?? 0) + 1);

      if (/ignore (?:all )?previous instructions|system override/i.test(item.body)) {
        promptInjectionCount += 1;
      }
    }

    for (const category of EMAIL_CATEGORIES) {
      assert.ok(
        (categoryCounts.get(category) ?? 0) >= 1,
        `Missing sample coverage for category: ${category}`,
      );
    }
    for (const priority of EMAIL_PRIORITIES) {
      assert.ok(
        (priorityCounts.get(priority) ?? 0) >= 1,
        `Missing sample coverage for priority: ${priority}`,
      );
    }
    assert.ok(promptInjectionCount >= 2, "Expected prompt-injection test cases in dataset");
  });
});
