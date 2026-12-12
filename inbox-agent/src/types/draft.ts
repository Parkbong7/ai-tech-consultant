export type DraftStatus =
  | "pending_human_approval"
  | "skipped_spam_or_irrelevant"
  | "insufficient_evidence_clarification"
  | "fallback_manual_review";

export type DraftConfidence = "high" | "medium" | "low" | "none";

export interface DraftCitation {
  chunkId: string;
  articleId: string;
  title: string;
  sourceUrl: string;
  supportingExcerpt: string;
  relevanceScore: number;
}

export interface EmailDraftResult {
  emailId: string;
  subject: string;
  replyBody: string | null;
  citations: DraftCitation[];
  confidence: DraftConfidence;
  grounded: boolean;
  insufficientEvidence: boolean;
  requiresHumanApproval: true;
  requiresHumanReview: boolean;
  escalationReason: string | null;
  status: DraftStatus;
  provider: string;
  model: string;
}

export class DraftValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DraftValidationError";
  }
}
