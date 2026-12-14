import { API_URLS, apiRequest } from "./client";
import type {
  AskRequest,
  AskResponse,
  FeedbackRecord,
  FeedbackSubmissionRequest,
  KnowledgeHealthResponse,
  KnowledgeStatsResponse,
} from "../types/api";

const KB_BASE = API_URLS.knowledgeBrain;

export const knowledgeBrainApi = {
  getHealth(): Promise<KnowledgeHealthResponse> {
    return apiRequest<KnowledgeHealthResponse>(`${KB_BASE}/api/knowledge/health`, {
      timeoutMs: 45_000,
    });
  },

  getStats(): Promise<KnowledgeStatsResponse> {
    return apiRequest<KnowledgeStatsResponse>(`${KB_BASE}/api/knowledge/stats`, {
      timeoutMs: 45_000,
    });
  },

  askQuestion(payload: AskRequest): Promise<AskResponse> {
    return apiRequest<AskResponse>(`${KB_BASE}/api/knowledge/ask`, {
      method: "POST",
      body: payload,
      timeoutMs: 60_000,
    });
  },

  submitFeedback(payload: FeedbackSubmissionRequest): Promise<FeedbackRecord> {
    return apiRequest<FeedbackRecord>(`${KB_BASE}/api/knowledge/feedback`, {
      method: "POST",
      body: payload,
      timeoutMs: 15_000,
    });
  },

  listFeedback(): Promise<FeedbackRecord[]> {
    return apiRequest<FeedbackRecord[]>(`${KB_BASE}/api/knowledge/feedback`, {
      timeoutMs: 10_000,
    });
  },
};
