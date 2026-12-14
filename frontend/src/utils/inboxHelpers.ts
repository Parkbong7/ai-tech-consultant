import type { EmailCategory, EmailDraftResult, InboxFeedbackInput } from "../types/api.ts";

export type ReviewerDecisionMode = "approved" | "edited" | "rejected";

export function normalizeDraftComparison(text: string): string {
  return text.replace(/\r\n/g, "\n").trim();
}

export function buildInboxFeedbackPayload(params: {
  emailId: string;
  category: EmailCategory;
  draft: EmailDraftResult;
  editedDraftText: string;
  commentText: string;
  mode: ReviewerDecisionMode;
}): { ok: true; payload: InboxFeedbackInput; textModified: boolean } | { ok: false; error: string } {
  const { emailId, category, draft, editedDraftText, commentText, mode } = params;
  const originalDraftText = draft.replyBody ?? `[NO_DRAFT:${draft.status}]`;
  const cleanedComment = commentText.trim();
  const cleanedEdited = editedDraftText.trim();

  if (mode === "approved") {
    if (!draft.replyBody) {
      return {
        ok: false,
        error: "Cannot approve unchanged because the AI skipped or failed to produce a draft.",
      };
    }
    return {
      ok: true,
      textModified: false,
      payload: {
        emailId,
        category,
        originalDraft: originalDraftText,
        finalDraft: draft.replyBody,
        approvedUnchanged: true,
        comment: cleanedComment || null,
      },
    };
  }

  if (mode === "rejected") {
    return {
      ok: true,
      textModified: true,
      payload: {
        emailId,
        category,
        originalDraft: originalDraftText,
        finalDraft: `[REJECTED BY HUMAN REVIEWER]${cleanedComment ? ` ${cleanedComment}` : ""}`,
        approvedUnchanged: false,
        comment: cleanedComment || "Draft rejected by reviewer.",
      },
    };
  }

  if (!cleanedEdited) {
    return {
      ok: false,
      error: "Edited reply text must not be empty when submitting an edited draft.",
    };
  }

  const textModified =
    normalizeDraftComparison(cleanedEdited) !== normalizeDraftComparison(originalDraftText);

  return {
    ok: true,
    textModified,
    payload: {
      emailId,
      category,
      originalDraft: originalDraftText,
      finalDraft: cleanedEdited,
      approvedUnchanged: false,
      comment: cleanedComment || null,
    },
  };
}
