import { useCallback, useEffect, useState } from "react";

import { scopeApi } from "../api/scopeApi";
import {
  ErrorAlert,
  LoadingState,
  ProposalReviewPanel,
  StatusBadge,
  approvalBadgeVariant,
  formatApprovalStatusLabel,
  type BadgeVariant,
} from "../components";
import type {
  GenerateProposalResponse,
  MeetingTranscriptInput,
  ProposalDecisionRecord,
  RequirementAnalysisResult,
  SavedProposalSummary,
} from "../types/api";

type ScopeTab = "requirements" | "research" | "estimates" | "proposal" | "saved";

function supportVariant(status: string): BadgeVariant {
  if (status === "supported") return "ok";
  if (status === "partially_supported") return "violet";
  if (status === "unsupported") return "err";
  return "warn";
}

function priorityVariant(priority: string): BadgeVariant {
  if (priority === "must_have") return "err";
  if (priority === "should_have") return "violet";
  return "neutral";
}

export function ScopePage() {
  const [meetingId, setMeetingId] = useState("mtg-ui-001");
  const [clientName, setClientName] = useState("");
  const [meetingTitle, setMeetingTitle] = useState("");
  const [participantsText, setParticipantsText] = useState("");
  const [transcriptText, setTranscriptText] = useState("");

  const [running, setRunning] = useState<"analyze" | "proposal" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [analysisResult, setAnalysisResult] = useState<RequirementAnalysisResult | null>(null);
  const [proposalResult, setProposalResult] = useState<GenerateProposalResponse | null>(null);
  const [activeTab, setActiveTab] = useState<ScopeTab>("requirements");

  const [savedProposals, setSavedProposals] = useState<SavedProposalSummary[]>([]);
  const [loadingSaved, setLoadingSaved] = useState(true);
  const [sampleIdx, setSampleIdx] = useState(0);

  const loadSavedProposals = useCallback(async () => {
    setLoadingSaved(true);
    try {
      const res = await scopeApi.listProposals();
      setSavedProposals(res.proposals);
    } catch {
      // Non-blocking on initial mount when backend is offline.
    } finally {
      setLoadingSaved(false);
    }
  }, []);

  useEffect(() => {
    void loadSavedProposals();
  }, [loadSavedProposals]);

  async function handleLoadSample() {
    setError(null);
    try {
      const meetings = await scopeApi.getSampleMeetings();
      if (meetings.length === 0) {
        setError("Sample meeting dataset is empty.");
        return;
      }
      const chosen = meetings[sampleIdx % meetings.length];
      setSampleIdx((prev) => (prev + 1) % meetings.length);
      setMeetingId(chosen.meeting_id);
      setClientName(chosen.client_name);
      setMeetingTitle(chosen.meeting_title);
      setParticipantsText((chosen.participants ?? []).join(", "));
      setTranscriptText(chosen.transcript_text);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load sample discovery meeting.",
      );
    }
  }

  async function handleOpenSavedProposal(proposalId: string) {
    setError(null);
    try {
      const detail = await scopeApi.getProposal(proposalId);
      setProposalResult(detail);
      setAnalysisResult(detail.extracted_requirements);
      setActiveTab("proposal");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : `Failed to load saved proposal ${proposalId}.`,
      );
    }
  }

  function handleProposalDecision(record: ProposalDecisionRecord) {
    setProposalResult((prev) =>
      prev && prev.proposal.proposal_id === record.proposal_id
        ? {
            ...prev,
            proposal: {
              ...prev.proposal,
              approval_status: record.approval_status,
            },
          }
        : prev,
    );
    void loadSavedProposals();
  }

  function buildPayload(): MeetingTranscriptInput {
    const participants = participantsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    return {
      meeting_id: meetingId.trim() || "mtg-ui-001",
      client_name: clientName.trim() || "Client Organization",
      meeting_title: meetingTitle.trim() || "Discovery Workshop",
      participants,
      transcript_text: transcriptText.trim(),
    };
  }

  async function handleAnalyzeOnly() {
    if (!transcriptText.trim()) {
      setError("Meeting transcript text cannot be empty.");
      return;
    }
    setRunning("analyze");
    setError(null);
    try {
      const res = await scopeApi.analyzeRequirements(buildPayload());
      setAnalysisResult(res);
      setProposalResult(null);
      setActiveTab("requirements");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Requirement analysis request failed.",
      );
    } finally {
      setRunning(null);
    }
  }

  async function handleGenerateProposal() {
    if (!transcriptText.trim()) {
      setError("Meeting transcript text cannot be empty.");
      return;
    }
    setRunning("proposal");
    setError(null);
    try {
      const res = await scopeApi.generateProposal(buildPayload());
      setProposalResult(res);
      setAnalysisResult(res.extracted_requirements);
      setActiveTab("proposal");
      await loadSavedProposals();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Proposal generation request failed.",
      );
    } finally {
      setRunning(null);
    }
  }

  const displayedAnalysis = proposalResult?.extracted_requirements ?? analysisResult;
  const configItems =
    proposalResult?.scope_items.filter((item) => item.work_type === "configuration") ?? [];
  const customItems =
    proposalResult?.scope_items.filter((item) => item.work_type === "custom_development") ?? [];

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Meeting-to-Scope Multi-Agent Workflow</h1>
          <p className="page-subtitle">
            Extract requirements, verify Brilliant Directories support via Knowledge Brain, estimate developer hours, and draft approval-gated proposals.
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => void handleLoadSample()}>
          Load Sample Meeting Transcript
        </button>
      </div>

      {/* Transcript Input Card */}
      <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
        <div className="grid-3">
          <div>
            <label className="metric-label">Meeting ID</label>
            <input
              className="input"
              value={meetingId}
              onChange={(e) => setMeetingId(e.target.value)}
            />
          </div>
          <div>
            <label className="metric-label">Client Name</label>
            <input
              className="input"
              placeholder="Northstar Business Directory"
              value={clientName}
              onChange={(e) => setClientName(e.target.value)}
            />
          </div>
          <div>
            <label className="metric-label">Meeting Title</label>
            <input
              className="input"
              placeholder="Discovery Call: Migration & Redirects"
              value={meetingTitle}
              onChange={(e) => setMeetingTitle(e.target.value)}
            />
          </div>
        </div>

        <div>
          <label className="metric-label">Participants (comma-separated)</label>
          <input
            className="input"
            placeholder="Alice Chen (Client VP), David Park (Tech Consultant)"
            value={participantsText}
            onChange={(e) => setParticipantsText(e.target.value)}
          />
        </div>

        <div>
          <label className="metric-label">Meeting Transcript</label>
          <textarea
            className="textarea"
            style={{ minHeight: "145px" }}
            placeholder="Paste client discovery meeting transcript..."
            value={transcriptText}
            onChange={(e) => setTranscriptText(e.target.value)}
          />
        </div>

        <div style={{ display: "flex", gap: "0.65rem", justifyContent: "flex-end", flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={running !== null || !transcriptText.trim()}
            onClick={() => void handleAnalyzeOnly()}
          >
            {running === "analyze" ? "Analyzing Requirements..." : "Analyze Requirements"}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={running !== null || !transcriptText.trim()}
            onClick={() => void handleGenerateProposal()}
          >
            {running === "proposal" ? "Running 4-Agent Pipeline..." : "Generate Full Proposal"}
          </button>
        </div>
      </section>

      {error && <ErrorAlert title="Meeting-to-Scope Error" message={error} />}
      {running && (
        <LoadingState
          lines={5}
          label={running === "proposal" ? "Running 4-Agent Meeting-to-Scope Pipeline" : "Extracting Structured Requirements"}
          detail={
            running === "proposal"
              ? "1. Requirement Analyst -> 2. Concurrent Knowledge Brain Research -> 3. Scope Estimator -> 4. Proposal Writer (human approval gated)"
              : "Identifying requirements, priorities, assumptions, and open ambiguities from transcript..."
          }
        />
      )}

      {proposalResult && (
        <>
          <div className="alert alert-warn" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
            <div>
              <strong>Human Approval Status ({proposalResult.proposal.proposal_id}):</strong>{" "}
              status={proposalResult.proposal.approval_status} · requires_human_approval=
              {String(proposalResult.proposal.requires_human_approval)} · auto_send_enabled=
              {String(proposalResult.proposal.auto_send_enabled)}
            </div>
            <StatusBadge
              variant={approvalBadgeVariant(proposalResult.proposal.approval_status)}
              label={formatApprovalStatusLabel(proposalResult.proposal.approval_status)}
            />
          </div>
          <ProposalReviewPanel
            proposalId={proposalResult.proposal.proposal_id}
            approvalStatus={proposalResult.proposal.approval_status}
            title="Proposal Human Review Decision"
            onDecisionRecorded={handleProposalDecision}
          />
        </>
      )}

      {/* Results Navigation Tabs */}
      {(displayedAnalysis || savedProposals.length > 0) && (
        <section className="card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <div className="tab-row">
            <button
              type="button"
              className={`tab-btn ${activeTab === "requirements" ? "active" : ""}`}
              onClick={() => setActiveTab("requirements")}
              disabled={!displayedAnalysis}
            >
              Requirements ({displayedAnalysis?.requirements.length ?? 0})
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "research" ? "active" : ""}`}
              onClick={() => setActiveTab("research")}
              disabled={!proposalResult}
            >
              Product Research ({proposalResult?.product_research.length ?? 0})
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "estimates" ? "active" : ""}`}
              onClick={() => setActiveTab("estimates")}
              disabled={!proposalResult}
            >
              Scope &amp; Estimates ({proposalResult?.scope_items.length ?? 0})
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "proposal" ? "active" : ""}`}
              onClick={() => setActiveTab("proposal")}
              disabled={!proposalResult}
            >
              Client Proposal
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "saved" ? "active" : ""}`}
              onClick={() => setActiveTab("saved")}
            >
              Saved Proposals ({savedProposals.length})
            </button>
          </div>

          {activeTab === "requirements" && displayedAnalysis && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
              <div>
                <div className="metric-label">Summary</div>
                <p style={{ margin: "0.3rem 0 0", fontSize: "0.9rem", color: "var(--text-secondary)" }}>
                  {displayedAnalysis.summary}
                </p>
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
                {displayedAnalysis.requirements.map((req) => (
                  <div key={req.requirement_id} className="citation-card">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                      <strong>
                        <span className="mono">{req.requirement_id}</span> · {req.title}
                      </strong>
                      <div style={{ display: "flex", gap: "0.35rem" }}>
                        <StatusBadge variant={priorityVariant(req.priority)} label={req.priority} />
                        <StatusBadge variant="neutral" label={req.category} />
                      </div>
                    </div>
                    <div style={{ fontSize: "0.85rem", color: "var(--text-secondary)" }}>{req.description}</div>
                    {req.assumptions.length > 0 && (
                      <div className="metric-label">Assumptions: {req.assumptions.join(" | ")}</div>
                    )}
                    {req.ambiguities.length > 0 && (
                      <div className="metric-label" style={{ color: "var(--status-warn)" }}>
                        Ambiguities: {req.ambiguities.join(" | ")}
                      </div>
                    )}
                  </div>
                ))}
              </div>
              {displayedAnalysis.open_questions.length > 0 && (
                <div className="card-elevated">
                  <div className="metric-label">Open Questions</div>
                  <ul style={{ margin: "0.4rem 0 0", paddingLeft: "1.2rem", fontSize: "0.85rem" }}>
                    {displayedAnalysis.open_questions.map((q) => (
                      <li key={q}>{q}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {activeTab === "research" && proposalResult && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              {proposalResult.product_research.map((item) => (
                <div key={item.requirement_id} className="citation-card" style={{ gap: "0.55rem" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
                    <strong>
                      <span className="mono">{item.requirement_id}</span> · {item.requirement_title}
                    </strong>
                    <StatusBadge variant={supportVariant(item.supported_status)} label={item.supported_status} />
                  </div>
                  <div style={{ fontSize: "0.86rem", color: "var(--text-secondary)" }}>{item.evidence}</div>
                  {item.limitations.length > 0 && (
                    <div className="metric-label" style={{ color: "var(--status-warn)" }}>
                      Limitations: {item.limitations.join(" | ")}
                    </div>
                  )}
                  <div className="metric-label">Citations ({item.citations.length})</div>
                  {item.citations.map((cite) => (
                    <div key={`${cite.chunk_id}-${cite.article_id}`} style={{ paddingLeft: "0.75rem", borderLeft: "2px solid var(--border-strong)" }}>
                      <a href={cite.source_url} target="_blank" rel="noreferrer" style={{ fontSize: "0.82rem", fontWeight: 600 }}>
                        {cite.title}
                      </a>{" "}
                      <span className="metric-label">(Score {cite.relevance_score.toFixed(3)})</span>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}

          {activeTab === "estimates" && proposalResult && (
            <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              <div className="grid-3">
                <div className="card-elevated">
                  <div className="metric-label">Configuration Work Items</div>
                  <div className="metric-value">{configItems.length}</div>
                </div>
                <div className="card-elevated">
                  <div className="metric-label">Custom Development Items</div>
                  <div className="metric-value">{customItems.length}</div>
                </div>
                <div className="card-elevated">
                  <div className="metric-label">Total Effort Range</div>
                  <div className="metric-value">
                    {proposalResult.proposal.total_min_hours} – {proposalResult.proposal.total_max_hours}h
                  </div>
                </div>
              </div>

              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Scope Item</th>
                      <th>Type</th>
                      <th>Hour Range</th>
                      <th>Complexity / Confidence</th>
                      <th>Rationale &amp; Uncertainties</th>
                    </tr>
                  </thead>
                  <tbody>
                    {proposalResult.scope_items.map((item) => {
                      const est = proposalResult.estimates.find((e) => e.scope_id === item.scope_id);
                      return (
                        <tr key={item.scope_id}>
                          <td>
                            <div className="mono">{item.scope_id}</div>
                            <strong>{item.title}</strong>
                            <div className="metric-label">{item.description}</div>
                          </td>
                          <td>
                            <StatusBadge
                              variant={item.work_type === "configuration" ? "ok" : "violet"}
                              label={item.work_type}
                            />
                          </td>
                          <td>
                            {est ? `${est.min_hours} – ${est.max_hours} hrs` : "N/A"}
                          </td>
                          <td>
                            {est ? (
                              <div style={{ display: "flex", flexDirection: "column", gap: "0.25rem" }}>
                                <StatusBadge variant="neutral" label={`complexity: ${est.complexity}`} />
                                <StatusBadge variant="neutral" label={`confidence: ${est.confidence}`} />
                              </div>
                            ) : (
                              "N/A"
                            )}
                          </td>
                          <td style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                            <div>{est?.explanation}</div>
                            {est && est.uncertainties.length > 0 && (
                              <div className="metric-label" style={{ marginTop: "0.25rem", color: "var(--status-warn)" }}>
                                Uncertainties: {est.uncertainties.join("; ")}
                              </div>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {activeTab === "proposal" && proposalResult && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
              <div className="grid-2">
                <div className="card-elevated">
                  <div className="metric-label">Project Overview</div>
                  <p style={{ margin: "0.35rem 0 0", fontSize: "0.88rem" }}>{proposalResult.proposal.project_overview}</p>
                </div>
                <div className="card-elevated">
                  <div className="metric-label">Proposed Solution</div>
                  <p style={{ margin: "0.35rem 0 0", fontSize: "0.88rem" }}>{proposalResult.proposal.proposed_solution}</p>
                </div>
              </div>

              <div className="grid-2">
                <div className="card-elevated">
                  <div className="metric-label">Deliverables</div>
                  <ul style={{ margin: "0.4rem 0 0", paddingLeft: "1.2rem", fontSize: "0.85rem" }}>
                    {proposalResult.proposal.deliverables.map((d) => <li key={d}>{d}</li>)}
                  </ul>
                </div>
                <div className="card-elevated">
                  <div className="metric-label">Scope of Work</div>
                  <ul style={{ margin: "0.4rem 0 0", paddingLeft: "1.2rem", fontSize: "0.85rem" }}>
                    {proposalResult.proposal.scope_of_work.map((s) => <li key={s}>{s}</li>)}
                  </ul>
                </div>
              </div>

              <div className="grid-3">
                <div className="card-elevated">
                  <div className="metric-label">Assumptions</div>
                  <ul style={{ margin: "0.4rem 0 0", paddingLeft: "1.2rem", fontSize: "0.83rem" }}>
                    {proposalResult.proposal.assumptions.map((a) => <li key={a}>{a}</li>)}
                  </ul>
                </div>
                <div className="card-elevated">
                  <div className="metric-label">Exclusions</div>
                  <ul style={{ margin: "0.4rem 0 0", paddingLeft: "1.2rem", fontSize: "0.83rem" }}>
                    {proposalResult.proposal.exclusions.map((ex) => <li key={ex}>{ex}</li>)}
                  </ul>
                </div>
                <div className="card-elevated">
                  <div className="metric-label">Open Questions</div>
                  <ul style={{ margin: "0.4rem 0 0", paddingLeft: "1.2rem", fontSize: "0.83rem" }}>
                    {proposalResult.proposal.open_questions.map((oq) => <li key={oq}>{oq}</li>)}
                  </ul>
                </div>
              </div>
            </div>
          )}

          {activeTab === "saved" && (
            <div className="table-wrap">
              {loadingSaved ? (
                <LoadingState lines={3} label="Loading saved proposals" />
              ) : savedProposals.length === 0 ? (
                <div className="metric-label">No persisted proposals found in ProposalStore yet.</div>
              ) : (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Proposal ID</th>
                      <th>Client &amp; Meeting</th>
                      <th>Hours</th>
                      <th>Approval Status</th>
                      <th>Generated</th>
                      <th>Review</th>
                    </tr>
                  </thead>
                  <tbody>
                    {savedProposals.map((item) => (
                      <tr key={item.proposal_id}>
                        <td className="mono">{item.proposal_id}</td>
                        <td>
                          <strong>{item.client_name}</strong>
                          <div className="metric-label">{item.meeting_title} ({item.meeting_id})</div>
                        </td>
                        <td>{item.total_min_hours} – {item.total_max_hours}h</td>
                        <td>
                          <StatusBadge
                            variant={approvalBadgeVariant(item.approval_status)}
                            label={formatApprovalStatusLabel(item.approval_status)}
                          />
                        </td>
                        <td>{new Date(item.generated_at).toLocaleString()}</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-secondary"
                            onClick={() => void handleOpenSavedProposal(item.proposal_id)}
                          >
                            Open &amp; Review
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}
        </section>
      )}
    </>
  );
}
