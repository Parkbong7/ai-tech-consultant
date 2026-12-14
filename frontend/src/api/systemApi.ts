import { API_URLS, apiRequest } from "./client";
import type {
  EvalRunReport,
  InboxHealthResponse,
  KnowledgeHealthResponse,
  ScopeHealthResponse,
} from "../types/api";

export interface ServiceProbeResult<T> {
  reachable: boolean;
  data?: T;
  error?: string;
}

export interface AllServiceHealth {
  knowledgeBrain: ServiceProbeResult<KnowledgeHealthResponse>;
  inboxAgent: ServiceProbeResult<InboxHealthResponse>;
  meetingToScope: ServiceProbeResult<ScopeHealthResponse>;
}

async function probeService<T>(url: string): Promise<ServiceProbeResult<T>> {
  try {
    const data = await apiRequest<T>(url, { timeoutMs: 45_000 });
    return { reachable: true, data };
  } catch (error) {
    return {
      reachable: false,
      error: error instanceof Error ? error.message : "Service unreachable",
    };
  }
}

export const systemApi = {
  async getAllServiceHealth(): Promise<AllServiceHealth> {
    const [knowledgeBrain, inboxAgent, meetingToScope] = await Promise.all([
      probeService<KnowledgeHealthResponse>(`${API_URLS.knowledgeBrain}/api/knowledge/health`),
      probeService<InboxHealthResponse>(`${API_URLS.inboxAgent}/health`),
      probeService<ScopeHealthResponse>(`${API_URLS.meetingToScope}/health`),
    ]);
    return { knowledgeBrain, inboxAgent, meetingToScope };
  },

  async getEvaluationRuns(): Promise<EvalRunReport[]> {
    const res = await apiRequest<{ runs: EvalRunReport[] }>("/static-data/evals-summary.json", {
      timeoutMs: 15_000,
    });
    return res.runs ?? [];
  },
};
