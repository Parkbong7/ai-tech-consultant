import { useCallback, useEffect, useState, type FormEvent } from "react";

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
  FollowUpAnalysisResponse,
  FollowUpSampleCase,
  GenerateProposalResponse,
  ProposalDecisionRecord,
  SavedProposalSummary,
} from "../types/api";
import {
  countScopeCoverage,
  formatHourDelta,
  groupComparisonsByStatus,
} from "../utils/followUpHelpers";

function changeStatusVariant(status: string): BadgeVariant {
  if (status === "unchanged") return "neutral";
  if (status === "modified") return "violet";
  if (status === "newly_added") return "ok";
  return "err";
}

function coverageVariant(coverage: string): BadgeVariant {
  if (coverage === "already_covered") return "neutral";
  if (coverage === "additional_configuration") return "ok";
  if (coverage === "additional_custom_development") return "violet";
  return "err";
}

export function FollowUpPage() {
  const [summaries, setSummaries] = useState<SavedProposalSummary[]>([]);
  const [selectedProposalId, setSelectedProposalId] = useState<string>("");
  const [selectedBaseline, setSelectedBaseline] = useState<GenerateProposalResponse | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [sampleFollowUps, setSampleFollowUps] = useState<FollowUpSampleCase[]>([]);
  const [selectedSampleId, setSelectedSampleId] = useState<string>("");

  const [followUpMeetingId, setFollowUpMeetingId] = useState("mtg-fu-001");
  const [followUpTranscript, setFollowUpTranscript] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);
  const [result, setResult] = useState<FollowUpAnalysisResponse | null>(null);

  const loadProposalDetail = useCallback(async (proposalId: string) => {
    if (!proposalId) {
      setSelectedBaseline(null);
      return;
    }
    setLoadingDetail(true);
    setLoadError(null);
    try {
      const detail = await scopeApi.getProposal(proposalId);
      setSelectedBaseline(detail);
    } catch (err) {
      setSelectedBaseline(null);
      setLoadError(
        err instanceof Error ? err.message : `Failed to load proposal ${proposalId}.`,
      );
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  const loadInitial = useCallback(async () => {
    setLoadingList(true);
    setLoadError(null);
    try {
      const [proposalsRes, samplesRes] = await Promise.allSettled([
        scopeApi.listProposals(),
        scopeApi.getSampleFollowUps(),
      ]);

      if (samplesRes.status === "fulfilled") {
        setSampleFollowUps(samplesRes.value);
        if (samplesRes.value[0]) {
          setSelectedSampleId(samplesRes.value[0].id);
        }
      }

      if (proposalsRes.status === "fulfilled") {
        const list = proposalsRes.value.proposals;
        setSummaries(list);
        const preferred =
          list.find((p) => p.proposal_id === "PROP-EVAL-BASE-001") ?? list[0];
        if (preferred) {
          setSelectedProposalId(preferred.proposal_id);
          await loadProposalDetail(preferred.proposal_id);
        }
      } else {
        setLoadError(
          proposalsRes.reason instanceof Error
            ? proposalsRes.reason.message
            : "Failed to load saved proposals from GET /api/scope/proposals.",
        );
      }
    } finally {
      setLoadingList(false);
    }
  }, [loadProposalDetail]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  async function handleProposalChange(nextId: string) {
    setSelectedProposalId(nextId);
    setResult(null);
    setAnalyzeError(null);
    await loadProposalDetail(nextId);
  }

  async function handleLoadSampleFollowUp() {
    const sample =
      sampleFollowUps.find((item) => item.id === selectedSampleId) ?? sampleFollowUps[0];
    if (!sample) {
      setAnalyzeError("No follow-up sample transcripts available.");
      return;
    }
    setAnalyzeError(null);
    setFollowUpMeetingId(sample.input.follow_up_meeting_id);
    setFollowUpTranscript(sample.input.follow_up_transcript);

    const matchingProposal = summaries.find(
      (s) => s.proposal_id === sample.input.original_proposal_id,
    );
    if (matchingProposal && selectedProposalId !== matchingProposal.proposal_id) {
      setSelectedProposalId(matchingProposal.proposal_id);
      await loadProposalDetail(matchingProposal.proposal_id);
    }
  }

  async function handleSubmitFollowUp(event: FormEvent) {
    event.preventDefault();
    if (!selectedBaseline) {
      setAnalyzeError("Select a valid saved original proposal first.");
      return;
    }
    if (!followUpTranscript.trim()) {
      setAnalyzeError("Follow-up meeting transcript cannot be blank.");
      return;
    }

    setAnalyzing(true);
    setAnalyzeError(null);
    try {
      const response = await scopeApi.analyzeFollowUp({
        original_proposal_id: selectedBaseline.proposal.proposal_id,
        original_meeting_id: selectedBaseline.meeting_id,
        follow_up_meeting_id: followUpMeetingId.trim() || `mtg-fu-${Date.now()}`,
        follow_up_transcript: followUpTranscript.trim(),
      });
      setResult(response);
    } catch (err) {
      setAnalyzeError(
        err instanceof Error ? err.message : "POST /api/scope/analyze-follow-up failed.",
      );
    } finally {
      setAnalyzing(false);
    }
  }

  const groupedComparisons = result
    ? groupComparisonsByStatus(result.requirement_comparisons)
    : null;
  const coverageCounts = result ? countScopeCoverage(result.scope_changes) : null;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Follow-up Meeting &amp; Scope Change Detection</h1>
          <p className="page-subtitle">
            Compare follow-up call transcripts against an existing saved proposal, detect scope drift, inspect out-of-scope evidence, and recalculate hours deterministically.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadInitial()}
          disabled={loadingList}
        >
          Reload Proposals
        </button>
      </div>

      {loadError && <ErrorAlert title="Proposal Store Error" message={loadError} />}

      {/* Select Original Proposal & Inspect Baseline */}
      <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
        <div className="card-header" style={{ marginBottom: 0 }}>
          <h2 className="card-title">1. Original Saved Proposal</h2>
          <span className="metric-label">GET /api/scope/proposals</span>
        </div>

        {loadingList ? (
          <LoadingState lines={2} label="Loading saved proposals" />
        ) : summaries.length === 0 ? (
          <div className="alert alert-warn">
            No saved proposals exist in ProposalStore yet. Generate a proposal in{" "}
            <strong>Meeting-to-Scope</strong> first.
          </div>
        ) : (
          <div className="grid-2">
            <div>
              <label className="metric-label">Select Saved Proposal</label>
              <select
                aria-label="Select saved proposal"
                className="select"
                value={selectedProposalId}
                onChange={(e) => void handleProposalChange(e.target.value)}
              >
                {summaries.map((item) => (
                  <option key={item.proposal_id} value={item.proposal_id}>
                    {item.proposal_id} · {item.client_name} ({item.meeting_id}) [{item.total_min_hours}-{item.total_max_hours}h]
                  </option>
                ))}
              </select>
            </div>
            {selectedBaseline && (
              <div className="card-elevated" style={{ display: "flex", flexDirection: "column", gap: "0.25rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span className="mono">{selectedBaseline.proposal.proposal_id}</span>
                  <StatusBadge
                    variant={approvalBadgeVariant(selectedBaseline.proposal.approval_status)}
                    label={formatApprovalStatusLabel(selectedBaseline.proposal.approval_status)}
                  />
                </div>
                <div style={{ fontSize: "0.84rem" }}>
                  <strong>Meeting ID:</strong> <span className="mono">{selectedBaseline.meeting_id}</span> ·{" "}
                  <strong>Original Hours:</strong> {selectedBaseline.proposal.total_min_hours} –{" "}
                  {selectedBaseline.proposal.total_max_hours}h
                </div>
              </div>
            )}
          </div>
        )}

        {loadingDetail && <LoadingState lines={3} label="Loading baseline proposal details" />}

        {selectedBaseline && !loadingDetail && (
          <div className="grid-3">
            <div className="card-elevated">
              <div className="metric-label">
                Original Requirements ({selectedBaseline.extracted_requirements.requirements.length})
              </div>
              <ul style={{ margin: "0.45rem 0 0", paddingLeft: "1.1rem", fontSize: "0.82rem", display: "flex", flexDirection: "column", gap: "0.3rem" }}>
                {selectedBaseline.extracted_requirements.requirements.map((req) => (
                  <li key={req.requirement_id}>
                    <span className="mono">{req.requirement_id}</span> · {req.title} ({req.priority})
                  </li>
                ))}
              </ul>
            </div>

            <div className="card-elevated">
              <div className="metric-label">Original Scope ({selectedBaseline.scope_items.length})</div>
              <ul style={{ margin: "0.45rem 0 0", paddingLeft: "1.1rem", fontSize: "0.82rem", display: "flex", flexDirection: "column", gap: "0.3rem" }}>
                {selectedBaseline.scope_items.map((item) => (
                  <li key={item.scope_id}>
                    <span className="mono">{item.scope_id}</span> [{item.work_type}] · {item.title}
                  </li>
                ))}
              </ul>
            </div>

            <div className="card-elevated">
              <div className="metric-label">Original Estimates ({selectedBaseline.estimates.length})</div>
              <ul style={{ margin: "0.45rem 0 0", paddingLeft: "1.1rem", fontSize: "0.82rem", display: "flex", flexDirection: "column", gap: "0.3rem" }}>
                {selectedBaseline.estimates.map((est) => (
                  <li key={est.scope_id}>
                    <span className="mono">{est.scope_id}</span>: {est.min_hours}–{est.max_hours}h ({est.confidence})
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </section>

      {/* Follow-up Transcript Submission */}
      <form onSubmit={(e) => void handleSubmitFollowUp(e)} className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
        <div className="card-header" style={{ marginBottom: 0 }}>
          <h2 className="card-title">2. Submit Follow-up Meeting Transcript</h2>
          {sampleFollowUps.length > 0 && (
            <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap", alignItems: "center" }}>
              <select
                aria-label="Select sample follow-up case"
                className="select"
                style={{ width: "auto", padding: "0.35rem 0.6rem", fontSize: "0.8rem" }}
                value={selectedSampleId}
                onChange={(e) => setSelectedSampleId(e.target.value)}
              >
                {sampleFollowUps.map((sample) => (
                  <option key={sample.id} value={sample.id}>
                    {sample.id}: {sample.input.follow_up_transcript.slice(0, 52)}...
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn-secondary"
                style={{ fontSize: "0.78rem", padding: "0.38rem 0.7rem" }}
                onClick={() => void handleLoadSampleFollowUp()}
              >
                Load Sample Follow-up
              </button>
            </div>
          )}
        </div>

        <div className="grid-2">
          <div>
            <label className="metric-label">Follow-up Meeting ID</label>
            <input
              className="input"
              value={followUpMeetingId}
              onChange={(e) => setFollowUpMeetingId(e.target.value)}
            />
          </div>
          <div>
            <label className="metric-label">Linked Original References (Auto-Matched)</label>
            <input
              className="input mono"
              readOnly
              value={
                selectedBaseline
                  ? `${selectedBaseline.proposal.proposal_id} / ${selectedBaseline.meeting_id}`
                  : "No proposal selected"
              }
            />
          </div>
        </div>

        <div>
          <label className="metric-label">Follow-up Transcript</label>
          <textarea
            className="textarea"
            style={{ minHeight: "130px" }}
            placeholder="Describe added, modified, removed, or unchanged client requests from the follow-up meeting..."
            value={followUpTranscript}
            onChange={(e) => setFollowUpTranscript(e.target.value)}
          />
        </div>

        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={analyzing || !selectedBaseline || !followUpTranscript.trim()}
          >
            {analyzing ? "Analyzing Scope Changes..." : "Run Follow-up Analysis"}
          </button>
        </div>
      </form>

      {analyzeError && <ErrorAlert title="Follow-up Analysis Error" message={analyzeError} />}
      {analyzing && (
        <LoadingState
          lines={5}
          label="Analyzing Follow-Up Scope Changes"
          detail="Comparing baseline requirements -> Researching modified/new asks in Knowledge Brain -> Recalculating deterministic hour deltas..."
        />
      )}

      {/* Follow-up Results */}
      {result && groupedComparisons && coverageCounts && (
        <>
          <div className="alert alert-warn" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
            <div>
              <strong>Revised Proposal ({result.revised_proposal.proposal_id}) — Mandatory Human Approval:</strong>{" "}
              approval_status={result.revised_proposal.approval_status} · requires_human_approval=
              {String(result.revised_proposal.requires_human_approval)} · auto_send_enabled=
              {String(result.revised_proposal.auto_send_enabled)}
            </div>
            <StatusBadge
              variant={approvalBadgeVariant(result.revised_proposal.approval_status)}
              label={formatApprovalStatusLabel(result.revised_proposal.approval_status)}
            />
          </div>

          <ProposalReviewPanel
            proposalId={result.revised_proposal.proposal_id}
            approvalStatus={result.revised_proposal.approval_status}
            title="Revised Proposal Human Review Decision"
            onDecisionRecorded={(record: ProposalDecisionRecord) => {
              setResult((prev) =>
                prev && prev.revised_proposal.proposal_id === record.proposal_id
                  ? {
                      ...prev,
                      revised_proposal: {
                        ...prev.revised_proposal,
                        approval_status: record.approval_status,
                      },
                    }
                  : prev,
              );
            }}
          />

          {/* Deterministic Revised Estimate Cards */}
          <section className="grid-4">
            <div className="card">
              <div className="metric-label">Original Hours</div>
              <div className="metric-value">
                {result.updated_estimates.original_total_min_hours} –{" "}
                {result.updated_estimates.original_total_max_hours}h
              </div>
            </div>
            <div className="card">
              <div className="metric-label">Revised Hours</div>
              <div className="metric-value">
                {result.updated_estimates.revised_total_min_hours} –{" "}
                {result.updated_estimates.revised_total_max_hours}h
              </div>
            </div>
            <div className="card">
              <div className="metric-label">Estimated Difference</div>
              <div className="metric-value" style={{ fontSize: "1.25rem" }}>
                {formatHourDelta(
                  result.updated_estimates.delta_min_hours,
                  result.updated_estimates.delta_max_hours,
                )}
              </div>
            </div>
            <div className="card">
              <div className="metric-label">Config / Custom Revised</div>
              <div className="metric-value" style={{ fontSize: "1.1rem" }}>
                Cfg {result.updated_estimates.revised_configuration_min_hours}-
                {result.updated_estimates.revised_configuration_max_hours}h · Cust{" "}
                {result.updated_estimates.revised_custom_development_min_hours}-
                {result.updated_estimates.revised_custom_development_max_hours}h
              </div>
            </div>
          </section>

          {/* Requirement Comparisons */}
          <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <h2 className="card-title">Requirement Comparison ({result.requirement_comparisons.length})</h2>
              <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                <StatusBadge variant="neutral" label={`Unchanged: ${groupedComparisons.unchanged.length}`} />
                <StatusBadge variant="violet" label={`Modified: ${groupedComparisons.modified.length}`} />
                <StatusBadge variant="ok" label={`Newly Added: ${groupedComparisons.newly_added.length}`} />
                <StatusBadge variant="err" label={`Removed: ${groupedComparisons.removed.length}`} />
              </div>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Requirement</th>
                    <th>Original ID</th>
                    <th>Status</th>
                    <th>Priority</th>
                    <th>Comparison Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {result.requirement_comparisons.map((comp) => (
                    <tr key={comp.requirement_key}>
                      <td>
                        <strong>{comp.title}</strong>
                        {comp.updated_description && (
                          <div className="metric-label">{comp.updated_description}</div>
                        )}
                      </td>
                      <td className="mono">{comp.original_requirement_id ?? "—"}</td>
                      <td>
                        <StatusBadge
                          variant={changeStatusVariant(comp.change_status)}
                          label={comp.change_status}
                        />
                      </td>
                      <td>{comp.priority}</td>
                      <td style={{ fontSize: "0.83rem", color: "var(--text-secondary)" }}>
                        {comp.reason}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {/* Scope Changes & Out-of-Scope Evidence */}
          <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <h2 className="card-title">Scope Change Detection ({result.scope_changes.length})</h2>
              <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                <StatusBadge variant="neutral" label={`Already Covered: ${coverageCounts.already_covered}`} />
                <StatusBadge variant="ok" label={`Add'l Config: ${coverageCounts.additional_configuration}`} />
                <StatusBadge variant="violet" label={`Add'l Custom Dev: ${coverageCounts.additional_custom_development}`} />
                <StatusBadge variant="err" label={`Out of Scope: ${coverageCounts.out_of_scope}`} />
              </div>
            </div>

            {result.scope_changes.length === 0 ? (
              <div className="card-elevated">No requirement changes or scope impacts detected.</div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
                {result.scope_changes.map((chg) => (
                  <div key={chg.change_id} className="citation-card">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                      <strong>
                        <span className="mono">{chg.change_id}</span> · {chg.title}
                      </strong>
                      <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                        <StatusBadge variant={changeStatusVariant(chg.change_status)} label={chg.change_status} />
                        <StatusBadge variant={coverageVariant(chg.coverage_status)} label={chg.coverage_status} />
                      </div>
                    </div>
                    <div style={{ fontSize: "0.85rem", color: "var(--text-secondary)" }}>{chg.rationale}</div>
                    {chg.out_of_scope && chg.out_of_scope_evidence && (
                      <div className="alert alert-error">
                        <strong>Out-of-Scope Supporting Evidence:</strong> {chg.out_of_scope_evidence}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Revised Estimate Table & Revised Proposal Summary */}
          <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <h2 className="card-title">Revised Effort Breakdown &amp; Proposal Revision</h2>
            <div className="alert alert-ok">{result.revised_proposal.change_summary}</div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Scope Item</th>
                    <th>Action</th>
                    <th>Work Type</th>
                    <th>Original</th>
                    <th>Revised</th>
                    <th>Delta</th>
                  </tr>
                </thead>
                <tbody>
                  {result.updated_estimates.items.map((item) => (
                    <tr key={`${item.scope_id}-${item.requirement_key}`}>
                      <td>
                        <div className="mono">{item.scope_id}</div>
                        <strong>{item.title}</strong>
                      </td>
                      <td>
                        <StatusBadge variant={changeStatusVariant(item.action)} label={item.action} />
                      </td>
                      <td>{item.work_type ?? "excluded"}</td>
                      <td>
                        {item.original_min_hours}–{item.original_max_hours}h
                      </td>
                      <td>
                        {item.revised_min_hours}–{item.revised_max_hours}h
                      </td>
                      <td className="mono">
                        {formatHourDelta(item.delta_min_hours, item.delta_max_hours)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {result.revised_proposal.out_of_scope_items.length > 0 && (
              <div className="card-elevated">
                <div className="metric-label">Out-of-Scope Items in Revised Proposal</div>
                <ul style={{ margin: "0.4rem 0 0", paddingLeft: "1.2rem", fontSize: "0.84rem" }}>
                  {result.revised_proposal.out_of_scope_items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
