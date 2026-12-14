export interface SourceCitation {
  chunk_id: string;
  article_id: string;
  title: string;
  source_url: string;
  supporting_excerpt: string;
  relevance_score: number;
}

export interface AskRequest {
  question: string;
  top_k?: number;
}

export interface AskResponse {
  question: string;
  answer: string;
  grounded: boolean;
  insufficient_evidence: boolean;
  provider: string;
  model: string;
  citations: SourceCitation[];
}

export interface VectorStoreStatus {
  status: "ok" | "empty" | "error";
  collection: string;
  chunk_count: number;
  detail: string | null;
}

export interface KnowledgeHealthResponse {
  status: "ok" | "degraded";
  service: string;
  llm_provider: string;
  embedding_provider: string;
  vector_store: VectorStoreStatus;
}

export interface KnowledgeStatsResponse {
  scraped_articles_count: number;
  chunked_articles_count: number;
  indexed_articles_count: number;
  indexed_chunks_count: number;
  feedback_count: number;
}

export interface FeedbackSubmissionRequest {
  question: string;
  generated_answer: string;
  expert_correction: string;
  citations: SourceCitation[];
  approved_by_expert: boolean;
  notes?: string | null;
}

export interface FeedbackRecord {
  feedback_id: string;
  question: string;
  generated_answer: string;
  expert_correction: string;
  citations: SourceCitation[];
  approved_by_expert: boolean;
  status: "pending_review" | "expert_approved";
  trusted_for_retrieval: boolean;
  notes: string | null;
  created_at: string;
}

export interface InboxHealthResponse {
  status: "ok" | "degraded";
  service: "inbox-agent";
  knowledgeBrain: {
    reachable: boolean;
    status: "ok" | "degraded" | "unreachable";
    chunkCount?: number;
  };
}

export type EmailCategory =
  | "product_how_to"
  | "account_billing"
  | "bug_incident"
  | "sales_scoping"
  | "feature_request"
  | "spam"
  | "other";

export type EmailPriority = "low" | "medium" | "high" | "urgent";

export interface EmailMessage {
  id: string;
  sender: string;
  subject: string;
  body: string;
}

export interface SampleEmailRecord extends EmailMessage {
  expectedCategory: EmailCategory;
  expectedPriority: EmailPriority;
  expectedHumanAttention: boolean;
}

export interface SampleEmailsResponse {
  total: number;
  emails: SampleEmailRecord[];
}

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

export interface DraftCitation {
  chunkId: string;
  articleId: string;
  title: string;
  sourceUrl: string;
  supportingExcerpt: string;
  relevanceScore: number;
}

export type DraftStatus =
  | "pending_human_approval"
  | "skipped_spam_or_irrelevant"
  | "insufficient_evidence_clarification"
  | "fallback_manual_review";

export interface EmailDraftResult {
  emailId: string;
  subject: string;
  replyBody: string | null;
  citations: DraftCitation[];
  confidence: "high" | "medium" | "low" | "none";
  grounded: boolean;
  insufficientEvidence: boolean;
  requiresHumanApproval: true;
  requiresHumanReview: boolean;
  escalationReason: string | null;
  status: DraftStatus;
  provider: string;
  model: string;
}

export interface ProcessEmailResponse {
  emailId: string;
  triage: TriageResult;
  draft: EmailDraftResult;
}

export interface InboxFeedbackInput {
  emailId: string;
  category: EmailCategory;
  originalDraft: string;
  finalDraft: string;
  approvedUnchanged?: boolean;
  comment?: string | null;
}

export interface InboxFeedbackRecord {
  feedbackId: string;
  emailId: string;
  category: EmailCategory;
  originalDraft: string;
  finalDraft: string;
  approvedUnchanged: boolean;
  comment: string | null;
  timestamp: string;
}

export interface InboxCategoryFeedbackStats {
  category: EmailCategory;
  totalReviewed: number;
  approvedUnchangedCount: number;
  editedCount: number;
  consecutiveUnchangedCount: number;
  correctionRate: number;
  recentCorrectionRate: number;
  qualityTrend: "improving" | "stable" | "declining" | "insufficient_data";
  autonomyEligible: boolean;
  eligibilityRevokedReason: string | null;
  autoSendEnabled: false;
}

export interface InboxFeedbackStatsResponse {
  totalFeedbackCount: number;
  totalApprovedUnchanged: number;
  totalEdited: number;
  overallCorrectionRate: number;
  autonomyThreshold: number;
  autoSendEnabled: false;
  categories?: Partial<Record<EmailCategory, InboxCategoryFeedbackStats>>;
}

export interface ScopeHealthResponse {
  status: "ok" | "degraded";
  service: "meeting-to-scope";
  knowledge_brain: {
    reachable: boolean;
    status: string;
    chunk_count?: number;
  };
}

export interface MeetingTranscriptInput {
  meeting_id: string;
  client_name: string;
  meeting_title: string;
  meeting_date?: string | null;
  participants: string[];
  transcript_text: string;
  notes?: string | null;
}

export type RequirementPriority = "must_have" | "should_have" | "nice_to_have";
export type SupportedStatus = "supported" | "partially_supported" | "unsupported" | "unknown";
export type ScopeWorkType = "configuration" | "custom_development";

export interface ExtractedRequirement {
  requirement_id: string;
  title: string;
  description: string;
  priority: RequirementPriority;
  category: string;
  assumptions: string[];
  ambiguities: string[];
  speaker_evidence: string | null;
}

export interface RequirementAnalysisResult {
  meeting_id: string;
  client_name: string;
  meeting_title: string;
  original_transcript: string;
  summary: string;
  requirements: ExtractedRequirement[];
  global_assumptions: string[];
  open_questions: string[];
  validation_fallback: boolean;
  fallback_reason: string | null;
  provider: string;
  model: string;
  analyzed_at: string;
}

export interface ProductResearchFinding {
  requirement_id: string;
  requirement_title: string;
  supported_status: SupportedStatus;
  evidence: string;
  article_titles: string[];
  citations: SourceCitation[];
  limitations: string[];
  validation_fallback: boolean;
  fallback_reason: string | null;
}

export interface ScopeItem {
  scope_id: string;
  requirement_id: string;
  title: string;
  work_type: ScopeWorkType;
  description: string;
  dependencies: string[];
  assumptions: string[];
  exclusions: string[];
}

export interface DeveloperEstimate {
  scope_id: string;
  min_hours: number;
  max_hours: number;
  complexity: "low" | "medium" | "high";
  confidence: "high" | "medium" | "low";
  explanation: string;
  uncertainties: string[];
}

export type ProposalApprovalStatus =
  | "pending_human_approval"
  | "approved"
  | "changes_requested"
  | "rejected";

export type ProposalDecisionType = "approved" | "changes_requested" | "rejected";

export interface ProposalDecisionRequest {
  decision: ProposalDecisionType;
  reviewer?: string | null;
  reviewer_notes?: string | null;
}

export interface ProposalDecisionRecord {
  decision_id: string;
  proposal_id: string;
  approval_status: ProposalApprovalStatus;
  reviewer: string;
  reviewer_notes: string | null;
  decided_at: string;
  auto_send_enabled: false;
}

export interface ClientProposal {
  proposal_id: string;
  meeting_id: string;
  client_name: string;
  project_overview: string;
  client_requirements: string[];
  existing_product_capabilities: string[];
  proposed_solution: string;
  scope_of_work: string[];
  deliverables: string[];
  estimated_development_effort: string;
  total_min_hours: number;
  total_max_hours: number;
  assumptions: string[];
  exclusions: string[];
  open_questions: string[];
  citations: SourceCitation[];
  approval_status: "pending_human_approval" | "approved" | "changes_requested" | "rejected";
  requires_human_approval: true;
  auto_send_enabled: false;
  validation_fallback: boolean;
  fallback_reason: string | null;
  generated_at: string;
}

export interface GenerateProposalResponse {
  meeting_id: string;
  original_transcript: string;
  extracted_requirements: RequirementAnalysisResult;
  product_research: ProductResearchFinding[];
  scope_items: ScopeItem[];
  estimates: DeveloperEstimate[];
  proposal: ClientProposal;
}

export interface SavedProposalSummary {
  proposal_id: string;
  meeting_id: string;
  client_name: string;
  meeting_title: string;
  project_overview: string;
  requirements_count: number;
  total_min_hours: number;
  total_max_hours: number;
  approval_status: ProposalApprovalStatus;
  requires_human_approval: true;
  auto_send_enabled: false;
  latest_decision?: ProposalDecisionRecord | null;
  generated_at: string;
}

export interface ProposalListResponse {
  total: number;
  proposals: SavedProposalSummary[];
}

export type RequirementChangeStatus = "unchanged" | "modified" | "newly_added" | "removed";
export type ScopeChangeCoverage =
  | "already_covered"
  | "additional_configuration"
  | "additional_custom_development"
  | "out_of_scope";

export interface FollowUpMeetingInput {
  original_meeting_id: string;
  original_proposal_id: string;
  follow_up_meeting_id: string;
  follow_up_transcript: string;
  client_name?: string | null;
  meeting_title?: string | null;
  meeting_date?: string | null;
  participants?: string[];
  notes?: string | null;
}

export interface RequirementComparisonItem {
  requirement_key: string;
  change_status: RequirementChangeStatus;
  original_requirement_id: string | null;
  follow_up_requirement_id: string | null;
  title: string;
  original_description: string | null;
  updated_description: string | null;
  priority: RequirementPriority;
  reason: string;
  speaker_evidence: string | null;
}

export interface ScopeChangeItem {
  change_id: string;
  requirement_key: string;
  original_requirement_id: string | null;
  title: string;
  change_status: RequirementChangeStatus;
  coverage_status: ScopeChangeCoverage;
  already_covered_by_original_scope: boolean;
  requires_additional_configuration: boolean;
  requires_additional_custom_development: boolean;
  out_of_scope: boolean;
  rationale: string;
  out_of_scope_evidence: string | null;
  affected_scope_ids: string[];
}

export interface RevisedScopeItemEstimate {
  scope_id: string;
  requirement_key: string;
  original_requirement_id: string | null;
  title: string;
  action: "unchanged" | "updated" | "added" | "removed" | "out_of_scope";
  work_type: ScopeWorkType | null;
  original_min_hours: number;
  original_max_hours: number;
  revised_min_hours: number;
  revised_max_hours: number;
  delta_min_hours: number;
  delta_max_hours: number;
  complexity: "low" | "medium" | "high";
  confidence: "high" | "medium" | "low";
  explanation: string;
  uncertainties: string[];
}

export interface RevisedEstimateSummary {
  items: RevisedScopeItemEstimate[];
  original_total_min_hours: number;
  original_total_max_hours: number;
  revised_total_min_hours: number;
  revised_total_max_hours: number;
  delta_min_hours: number;
  delta_max_hours: number;
  revised_configuration_min_hours: number;
  revised_configuration_max_hours: number;
  revised_custom_development_min_hours: number;
  revised_custom_development_max_hours: number;
  hour_change_summary: string;
  validation_fallback: boolean;
  fallback_reason: string | null;
}

export interface RevisedProposal {
  proposal_id: string;
  original_proposal_id: string;
  original_meeting_id: string;
  follow_up_meeting_id: string;
  client_name: string;
  change_summary: string;
  original_scope: string[];
  added_requirements: string[];
  modified_requirements: string[];
  removed_requirements: string[];
  out_of_scope_items: string[];
  revised_estimates: RevisedEstimateSummary;
  proposed_solution: string;
  deliverables: string[];
  assumptions: string[];
  exclusions: string[];
  open_questions: string[];
  citations: SourceCitation[];
  approval_status: ClientProposal["approval_status"];
  requires_human_approval: true;
  auto_send_enabled: false;
  validation_fallback: boolean;
  fallback_reason: string | null;
  generated_at: string;
}

export interface FollowUpAnalysisResponse {
  original_meeting_id: string;
  original_proposal_id: string;
  follow_up_meeting_id: string;
  follow_up_transcript: string;
  requirement_comparisons: RequirementComparisonItem[];
  scope_changes: ScopeChangeItem[];
  product_research: ProductResearchFinding[];
  updated_estimates: RevisedEstimateSummary;
  revised_proposal: RevisedProposal;
  validation_fallback: boolean;
  fallback_reason: string | null;
}

export interface FollowUpSampleCase {
  id: string;
  kind: "follow_up";
  input: FollowUpMeetingInput;
  evaluation_criteria: string;
}

export interface EvalCaseResult {
  case_id: string;
  success: boolean;
  error: string | null;
  provider: string;
  model: string;
  latency_ms: number | null;
  token_usage?: {
    prompt_tokens: number | null;
    completion_tokens: number | null;
    total_tokens: number | null;
    estimated_cost_usd: number | null;
    availability?: string;
  };
  scores: Record<string, number | boolean | null>;
}

export interface EvalTaskSummary {
  total_cases: number;
  executed_successfully: number;
  failed_cases: number;
  passed_cases: number;
  pass_rate: number;
  metrics: Record<string, number | null>;
  latency: {
    count: number;
    min_ms: number | null;
    mean_ms: number | null;
    p50_ms: number | null;
    p95_ms: number | null;
    max_ms: number | null;
  };
  token_usage: {
    prompt_tokens: number | null;
    completion_tokens: number | null;
    total_tokens: number | null;
    estimated_cost_usd: number | null;
  };
}

export interface EvalRunReport {
  fileName?: string;
  run_id: string;
  generated_at: string;
  execution_mode: "live_http" | "mock_offline";
  provider: string;
  model: string;
  task_filter: string;
  claude_access_available: boolean;
  tasks: Record<string, EvalTaskSummary>;
  cases?: Record<string, EvalCaseResult[]>;
}
