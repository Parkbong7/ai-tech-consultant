import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

import {
  FeedbackValidationError,
  type CategoryFeedbackStats,
  type FeedbackRecord,
  type FeedbackStatsResponse,
  type FeedbackSubmissionInput,
  type QualityTrend,
} from "../types/feedback.js";
import { EMAIL_CATEGORIES, type EmailCategory } from "../types/triage.js";

export const AUTONOMY_CONSECUTIVE_THRESHOLD = 20;
const DEFAULT_RECENT_WINDOW = 10;
const DEFAULT_DECLINE_DELTA = 0.2;
const CATEGORY_SET = new Set<string>(EMAIL_CATEGORIES);

export interface FeedbackServiceOptions {
  consecutiveThreshold?: number;
  recentWindowSize?: number;
  declineDeltaThreshold?: number;
}

function roundRate(value: number): number {
  return Math.round(value * 10_000) / 10_000;
}

function normalizeDraftText(text: string): string {
  return text.replace(/\r\n/g, "\n").trim();
}

export function validateFeedbackSubmission(
  raw: unknown,
): {
  emailId: string;
  category: EmailCategory;
  originalDraft: string;
  finalDraft: string;
  approvedUnchanged: boolean;
  comment: string | null;
} {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new FeedbackValidationError("Feedback payload must be a JSON object.");
  }

  const input = raw as Record<string, unknown>;
  const emailId = typeof input.emailId === "string" ? input.emailId.trim() : "";
  if (!emailId) {
    throw new FeedbackValidationError("emailId must not be empty.");
  }

  if (typeof input.category !== "string" || !CATEGORY_SET.has(input.category)) {
    throw new FeedbackValidationError(`Invalid or missing category: ${String(input.category)}`);
  }
  const category = input.category as EmailCategory;

  const originalDraft = typeof input.originalDraft === "string" ? input.originalDraft.trim() : "";
  const finalDraft = typeof input.finalDraft === "string" ? input.finalDraft.trim() : "";
  if (!originalDraft) {
    throw new FeedbackValidationError("originalDraft must not be empty.");
  }
  if (!finalDraft) {
    throw new FeedbackValidationError("finalDraft must not be empty.");
  }

  const textsMatch = normalizeDraftText(originalDraft) === normalizeDraftText(finalDraft);
  if (input.approvedUnchanged !== undefined && typeof input.approvedUnchanged !== "boolean") {
    throw new FeedbackValidationError("approvedUnchanged must be a boolean when provided.");
  }
  if (input.approvedUnchanged === true && !textsMatch) {
    throw new FeedbackValidationError(
      "approvedUnchanged cannot be true when finalDraft differs from originalDraft.",
    );
  }
  const approvedUnchanged =
    input.approvedUnchanged !== undefined ? input.approvedUnchanged && textsMatch : textsMatch;

  if (input.comment !== undefined && input.comment !== null && typeof input.comment !== "string") {
    throw new FeedbackValidationError("comment must be a string or null.");
  }
  const comment =
    typeof input.comment === "string" && input.comment.trim() ? input.comment.trim() : null;

  return {
    emailId,
    category,
    originalDraft,
    finalDraft,
    approvedUnchanged,
    comment,
  };
}

/**
 * Persistent human feedback and autonomy-eligibility tracker.
 * Eligibility never enables automatic email sending; human approval remains mandatory.
 */
export class FeedbackService {
  private readonly consecutiveThreshold: number;
  private readonly recentWindowSize: number;
  private readonly declineDeltaThreshold: number;

  constructor(
    private readonly storageFilePath: string,
    options: FeedbackServiceOptions = {},
  ) {
    this.consecutiveThreshold = options.consecutiveThreshold ?? AUTONOMY_CONSECUTIVE_THRESHOLD;
    this.recentWindowSize = options.recentWindowSize ?? DEFAULT_RECENT_WINDOW;
    this.declineDeltaThreshold = options.declineDeltaThreshold ?? DEFAULT_DECLINE_DELTA;
  }

  private loadRecords(): FeedbackRecord[] {
    if (!fs.existsSync(this.storageFilePath)) {
      return [];
    }
    const rawText = fs.readFileSync(this.storageFilePath, "utf-8").trim();
    if (!rawText) {
      return [];
    }
    const parsed = JSON.parse(rawText) as unknown;
    if (!Array.isArray(parsed)) {
      throw new Error(`Corrupted feedback storage format in ${this.storageFilePath}`);
    }
    return parsed as FeedbackRecord[];
  }

  private saveRecords(records: FeedbackRecord[]): void {
    const dir = path.dirname(this.storageFilePath);
    fs.mkdirSync(dir, { recursive: true });
    const tmpFile = `${this.storageFilePath}.${process.pid}.tmp`;
    fs.writeFileSync(tmpFile, JSON.stringify(records, null, 2), "utf-8");
    fs.renameSync(tmpFile, this.storageFilePath);
  }

  recordFeedback(input: FeedbackSubmissionInput): FeedbackRecord {
    const validated = validateFeedbackSubmission(input);
    const records = this.loadRecords();

    const record: FeedbackRecord = {
      feedbackId: randomUUID().slice(0, 12),
      emailId: validated.emailId,
      category: validated.category,
      originalDraft: validated.originalDraft,
      finalDraft: validated.finalDraft,
      approvedUnchanged: validated.approvedUnchanged,
      comment: validated.comment,
      timestamp: new Date().toISOString(),
    };

    records.push(record);
    this.saveRecords(records);
    return record;
  }

  listFeedback(category?: EmailCategory): FeedbackRecord[] {
    const records = this.loadRecords();
    if (category) {
      return records.filter((r) => r.category === category);
    }
    return records;
  }

  private computeCategoryStats(
    category: EmailCategory,
    records: FeedbackRecord[],
  ): CategoryFeedbackStats {
    const totalReviewed = records.length;
    const approvedUnchangedCount = records.filter((r) => r.approvedUnchanged).length;
    const editedCount = totalReviewed - approvedUnchangedCount;
    const correctionRate = totalReviewed > 0 ? roundRate(editedCount / totalReviewed) : 0;

    // Track current consecutive streak and whether this category previously earned eligibility
    let consecutiveUnchangedCount = 0;
    let wasEverEligible = false;
    for (const rec of records) {
      if (rec.approvedUnchanged) {
        consecutiveUnchangedCount += 1;
        if (consecutiveUnchangedCount >= this.consecutiveThreshold) {
          wasEverEligible = true;
        }
      } else {
        consecutiveUnchangedCount = 0;
      }
    }

    const recentSlice = records.slice(-this.recentWindowSize);
    const recentEdits = recentSlice.filter((r) => !r.approvedUnchanged).length;
    const recentCorrectionRate =
      recentSlice.length > 0 ? roundRate(recentEdits / recentSlice.length) : 0;

    let qualityTrend: QualityTrend = "insufficient_data";
    const earlierSlice = records.slice(0, Math.max(0, records.length - recentSlice.length));
    if (totalReviewed >= 4) {
      const splitPoint = Math.max(1, Math.floor(totalReviewed / 2));
      const baseline = earlierSlice.length > 0 ? earlierSlice : records.slice(0, splitPoint);
      const latest = earlierSlice.length > 0 ? recentSlice : records.slice(splitPoint);
      const baselineRate =
        baseline.filter((r) => !r.approvedUnchanged).length / baseline.length;
      const latestRate = latest.filter((r) => !r.approvedUnchanged).length / latest.length;
      const delta = latestRate - baselineRate;

      if (delta >= this.declineDeltaThreshold) {
        qualityTrend = "declining";
      } else if (delta <= -this.declineDeltaThreshold) {
        qualityTrend = "improving";
      } else {
        qualityTrend = "stable";
      }
    }

    const significantDecline =
      qualityTrend === "declining" || recentCorrectionRate >= this.declineDeltaThreshold;

    let autonomyEligible =
      consecutiveUnchangedCount >= this.consecutiveThreshold && !significantDecline;
    let eligibilityRevokedReason: string | null = null;

    if (!autonomyEligible && wasEverEligible) {
      if (significantDecline) {
        eligibilityRevokedReason =
          `Quality decline detected (recentCorrectionRate=${recentCorrectionRate}, trend=${qualityTrend}); eligibility revoked.`;
      } else {
        eligibilityRevokedReason =
          `Edited draft reset consecutive unchanged streak (${consecutiveUnchangedCount}/${this.consecutiveThreshold}); eligibility revoked.`;
      }
    }

    return {
      category,
      totalReviewed,
      approvedUnchangedCount,
      editedCount,
      consecutiveUnchangedCount,
      correctionRate,
      recentCorrectionRate,
      qualityTrend,
      autonomyEligible,
      eligibilityRevokedReason,
      autoSendEnabled: false,
    };
  }

  getStats(): FeedbackStatsResponse {
    const allRecords = this.loadRecords();
    const byCategory = new Map<EmailCategory, FeedbackRecord[]>();
    for (const cat of EMAIL_CATEGORIES) {
      byCategory.set(cat, []);
    }
    for (const record of allRecords) {
      const list = byCategory.get(record.category);
      if (list) {
        list.push(record);
      }
    }

    const categories = {} as Record<EmailCategory, CategoryFeedbackStats>;
    for (const cat of EMAIL_CATEGORIES) {
      categories[cat] = this.computeCategoryStats(cat, byCategory.get(cat) ?? []);
    }

    const totalFeedbackCount = allRecords.length;
    const totalApprovedUnchanged = allRecords.filter((r) => r.approvedUnchanged).length;
    const totalEdited = totalFeedbackCount - totalApprovedUnchanged;

    return {
      totalFeedbackCount,
      totalApprovedUnchanged,
      totalEdited,
      overallCorrectionRate:
        totalFeedbackCount > 0 ? roundRate(totalEdited / totalFeedbackCount) : 0,
      autonomyThreshold: this.consecutiveThreshold,
      autoSendEnabled: false,
      categories,
    };
  }
}
