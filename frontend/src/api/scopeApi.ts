import { API_URLS, apiRequest } from "./client";
import type {
  FollowUpAnalysisResponse,
  FollowUpMeetingInput,
  FollowUpSampleCase,
  GenerateProposalResponse,
  MeetingTranscriptInput,
  ProposalDecisionRecord,
  ProposalDecisionRequest,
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
      timeoutMs: 45_000,
    });
  },

  getProposal(proposalId: string): Promise<GenerateProposalResponse> {
    return apiRequest<GenerateProposalResponse>(
      `${SCOPE_BASE}/api/scope/proposals/${encodeURIComponent(proposalId)}`,
      { timeoutMs: 45_000 },
    );
  },

  analyzeFollowUp(payload: FollowUpMeetingInput): Promise<FollowUpAnalysisResponse> {
    return apiRequest<FollowUpAnalysisResponse>(`${SCOPE_BASE}/api/scope/analyze-follow-up`, {
      method: "POST",
      body: payload,
      timeoutMs: 150_000,
    });
  },

  submitProposalDecision(
    proposalId: string,
    payload: ProposalDecisionRequest,
  ): Promise<ProposalDecisionRecord> {
    return apiRequest<ProposalDecisionRecord>(
      `${SCOPE_BASE}/api/scope/proposals/${encodeURIComponent(proposalId)}/decision`,
      {
        method: "POST",
        body: payload,
        timeoutMs: 45_000,
      },
    );
  },

  getProposalDecisions(proposalId: string): Promise<ProposalDecisionRecord[]> {
    return apiRequest<ProposalDecisionRecord[]>(
      `${SCOPE_BASE}/api/scope/proposals/${encodeURIComponent(proposalId)}/decisions`,
      { timeoutMs: 45_000 },
    );
  },

  async getSampleMeetings(): Promise<MeetingTranscriptInput[]> {
    const res = await apiRequest<{ meetings: MeetingTranscriptInput[] }>(
      "/static-data/sample-meeting.json",
      { timeoutMs: 15_000 },
    );
    return res.meetings ?? [];
  },

  async getSampleFollowUps(): Promise<FollowUpSampleCase[]> {
    const res = await apiRequest<{ followUps: FollowUpSampleCase[] }>(
      "/static-data/sample-followups.json",
      { timeoutMs: 15_000 },
    );
    return res.followUps ?? [];
  },
};
