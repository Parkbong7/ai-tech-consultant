import type { EmailCategory } from "./triage.js";

export type QualityTrend = "improving" | "stable" | "declining" | "insufficient_data";

export interface FeedbackSubmissionInput {
  emailId: string;
  category: EmailCategory;
  originalDraft: string;
  finalDraft: string;
  approvedUnchanged?: boolean;
  comment?: string | null;
}

export interface FeedbackRecord {
  feedbackId: string;
  emailId: string;
  category: EmailCategory;
  originalDraft: string;
  finalDraft: string;
  approvedUnchanged: boolean;
  comment: string | null;
  timestamp: string;
}

export interface CategoryFeedbackStats {
  category: EmailCategory;
  totalReviewed: number;
  approvedUnchangedCount: number;
  editedCount: number;
  consecutiveUnchangedCount: number;
  correctionRate: number;
  recentCorrectionRate: number;
  qualityTrend: QualityTrend;
  autonomyEligible: boolean;
  eligibilityRevokedReason: string | null;
  autoSendEnabled: false;
}

export interface FeedbackStatsResponse {
  totalFeedbackCount: number;
  totalApprovedUnchanged: number;
  totalEdited: number;
  overallCorrectionRate: number;
  autonomyThreshold: number;
  autoSendEnabled: false;
  categories: Record<EmailCategory, CategoryFeedbackStats>;
}

export class FeedbackValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FeedbackValidationError";
  }
}
