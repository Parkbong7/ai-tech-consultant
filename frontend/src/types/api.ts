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
  status: "ok" | "error";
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

export interface ScopeHealthResponse {
  status: "ok" | "degraded";
  service: "meeting-to-scope";
  knowledge_brain: {
    reachable: boolean;
    status: string;
    chunk_count?: number;
  };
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
}
