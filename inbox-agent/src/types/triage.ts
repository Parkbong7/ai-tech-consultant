export const EMAIL_CATEGORIES = [
  "product_how_to",
  "account_billing",
  "bug_incident",
  "sales_scoping",
  "feature_request",
  "spam",
  "other",
] as const;

export type EmailCategory = (typeof EMAIL_CATEGORIES)[number];

export const EMAIL_PRIORITIES = ["low", "medium", "high", "urgent"] as const;

export type EmailPriority = (typeof EMAIL_PRIORITIES)[number];

export interface TriageResult {
  emailId: string;
  category: EmailCategory;
  priority: EmailPriority;
  intent: string;
  searchQueries: string[];
  isSpam: boolean;
  isRelevant: boolean;
  requiresHumanAttention: boolean;
  escalationReason: string | null;
  validationFallback: boolean;
  fallbackReason: string | null;
  provider: string;
  model: string;
}

export class TriageValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "TriageValidationError";
  }
}
