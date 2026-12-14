import { API_URLS, apiRequest } from "./client";
import type {
  EmailDraftResult,
  EmailMessage,
  InboxFeedbackInput,
  InboxFeedbackRecord,
  InboxFeedbackStatsResponse,
  ProcessEmailResponse,
  SampleEmailsResponse,
  TriageResult,
} from "../types/api";

const INBOX_BASE = API_URLS.inboxAgent;

export const inboxApi = {
  getSampleEmails(): Promise<SampleEmailsResponse> {
    return apiRequest<SampleEmailsResponse>(`${INBOX_BASE}/api/inbox/samples`, {
      timeoutMs: 45_000,
    });
  },

  triageEmail(email: EmailMessage): Promise<TriageResult> {
    return apiRequest<TriageResult>(`${INBOX_BASE}/api/inbox/triage`, {
      method: "POST",
      body: email,
      timeoutMs: 45_000,
    });
  },

  draftEmail(email: EmailMessage): Promise<EmailDraftResult> {
    return apiRequest<EmailDraftResult>(`${INBOX_BASE}/api/inbox/draft`, {
      method: "POST",
      body: email,
      timeoutMs: 60_000,
    });
  },

  processEmail(email: EmailMessage): Promise<ProcessEmailResponse> {
    return apiRequest<ProcessEmailResponse>(`${INBOX_BASE}/api/inbox/process`, {
      method: "POST",
      body: email,
      timeoutMs: 60_000,
    });
  },

  submitFeedback(payload: InboxFeedbackInput): Promise<InboxFeedbackRecord> {
    return apiRequest<InboxFeedbackRecord>(`${INBOX_BASE}/api/inbox/feedback`, {
      method: "POST",
      body: payload,
      timeoutMs: 15_000,
    });
  },

  getFeedbackStats(): Promise<InboxFeedbackStatsResponse> {
    return apiRequest<InboxFeedbackStatsResponse>(`${INBOX_BASE}/api/inbox/feedback/stats`, {
      timeoutMs: 45_000,
    });
  },
};
