import { API_URLS, apiRequest } from "./client";
import type {
  GenerateProposalResponse,
  MeetingTranscriptInput,
  ProposalListResponse,
  RequirementAnalysisResult,
} from "../types/api";

const SCOPE_BASE = API_URLS.meetingToScope;

export const scopeApi = {
  analyzeRequirements(payload: MeetingTranscriptInput): Promise<RequirementAnalysisResult> {
    return apiRequest<RequirementAnalysisResult>(`${SCOPE_BASE}/api/scope/analyze-requirements`, {
      method: "POST",
      body: payload,
      timeoutMs: 60_000,
    });
  },

  generateProposal(payload: MeetingTranscriptInput): Promise<GenerateProposalResponse> {
    return apiRequest<GenerateProposalResponse>(`${SCOPE_BASE}/api/scope/generate-proposal`, {
      method: "POST",
      body: payload,
      timeoutMs: 150_000,
    });
  },

  listProposals(): Promise<ProposalListResponse> {
    return apiRequest<ProposalListResponse>(`${SCOPE_BASE}/api/scope/proposals`, {
      timeoutMs: 8_000,
    });
  },

  async getSampleMeetings(): Promise<MeetingTranscriptInput[]> {
    const res = await apiRequest<{ meetings: MeetingTranscriptInput[] }>("/__samples/meeting", {
      timeoutMs: 8_000,
    });
    return res.meetings ?? [];
  },
};
