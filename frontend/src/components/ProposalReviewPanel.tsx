import { useCallback, useEffect, useState } from "react";

import { scopeApi } from "../api/scopeApi";
import type {
  ProposalApprovalStatus,
  ProposalDecisionRecord,
  ProposalDecisionType,
} from "../types/api";
import { ErrorAlert } from "./ErrorAlert";
import { StatusBadge, type BadgeVariant } from "./StatusBadge";

interface ProposalReviewPanelProps {
  proposalId: string;
  approvalStatus: ProposalApprovalStatus;
  title?: string;
  onDecisionRecorded?: (record: ProposalDecisionRecord) => void;
}

export function approvalBadgeVariant(status: ProposalApprovalStatus): BadgeVariant {
  if (status === "approved") return "ok";
  if (status === "changes_requested") return "violet";
  if (status === "rejected") return "err";
  return "warn";
}

export function formatApprovalStatusLabel(status: ProposalApprovalStatus): string {
  if (status === "approved") return "Approved";
  if (status === "changes_requested") return "Changes Requested";
  if (status === "rejected") return "Rejected";
  return "Pending Human Approval";
}

export function ProposalReviewPanel({
  proposalId,
  approvalStatus,
  title = "Human Review & Approval Gate",
  onDecisionRecorded,
}: ProposalReviewPanelProps) {
  const [reviewer, setReviewer] = useState("Consultant Lead");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState<ProposalDecisionType | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<ProposalDecisionRecord[]>([]);
  const [currentStatus, setCurrentStatus] = useState<ProposalApprovalStatus>(approvalStatus);

  useEffect(() => {
    setCurrentStatus(approvalStatus);
    setError(null);
  }, [proposalId, approvalStatus]);

  const loadDecisions = useCallback(async () => {
    try {
      const records = await scopeApi.getProposalDecisions(proposalId);
      setHistory(records);
      if (records.length > 0) {
        setCurrentStatus(records[records.length - 1].approval_status);
      }
    } catch {
      setHistory([]);
    }
  }, [proposalId]);

  useEffect(() => {
    void loadDecisions();
  }, [loadDecisions]);

  async function handleDecision(decision: ProposalDecisionType) {
    setSubmitting(decision);
    setError(null);
    try {
      const record = await scopeApi.submitProposalDecision(proposalId, {
        decision,
        reviewer: reviewer.trim() || null,
        reviewer_notes: notes.trim() || null,
      });
      setCurrentStatus(record.approval_status);
      setHistory((prev) => [...prev, record]);
      setNotes("");
      onDecisionRecorded?.(record);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to persist proposal review decision.",
      );
    } finally {
      setSubmitting(null);
    }
  }

  return (
    <section
      className="card-elevated"
      style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "0.5rem",
        }}
      >
        <div>
          <strong>{title}</strong>{" "}
          <span className="mono" style={{ fontSize: "0.82rem" }}>
            ({proposalId})
          </span>
          <div className="metric-label">
            Client sending disabled (`auto_send_enabled=false`) — decisions persist locally for manual delivery only.
          </div>
        </div>
        <StatusBadge
          variant={approvalBadgeVariant(currentStatus)}
          label={formatApprovalStatusLabel(currentStatus)}
        />
      </div>

      {error && <ErrorAlert title="Decision Persistence Error" message={error} />}

      <div className="grid-2">
        <div className="field">
          <label className="field-label" htmlFor={`reviewer-${proposalId}`}>
            Reviewer Name
          </label>
          <input
            id={`reviewer-${proposalId}`}
            className="input"
            value={reviewer}
            onChange={(e) => setReviewer(e.target.value)}
            placeholder="e.g. Consultant Lead"
          />
        </div>
        <div className="field">
          <label className="field-label" htmlFor={`notes-${proposalId}`}>
            Review Notes / Revision Guidance
          </label>
          <input
            id={`notes-${proposalId}`}
            className="input"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Optional approval note, change request, or rejection reason"
          />
        </div>
      </div>

      <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-primary"
          disabled={submitting !== null}
          onClick={() => void handleDecision("approved")}
        >
          {submitting === "approved" ? "Approving..." : "Approve Proposal"}
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={submitting !== null}
          onClick={() => void handleDecision("changes_requested")}
        >
          {submitting === "changes_requested" ? "Saving..." : "Request Changes"}
        </button>
        <button
          type="button"
          className="btn btn-danger"
          disabled={submitting !== null}
          onClick={() => void handleDecision("rejected")}
        >
          {submitting === "rejected" ? "Rejecting..." : "Reject Proposal"}
        </button>
      </div>

      {history.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
          <div className="metric-label">Persisted Decision Audit Trail ({history.length})</div>
          {history
            .slice()
            .reverse()
            .map((entry) => (
              <div
                key={entry.decision_id}
                className="citation-card"
                style={{ padding: "0.55rem 0.75rem" }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "0.5rem",
                    flexWrap: "wrap",
                  }}
                >
                  <div>
                    <StatusBadge
                      variant={approvalBadgeVariant(entry.approval_status)}
                      label={entry.approval_status}
                    />{" "}
                    <strong style={{ marginLeft: "0.4rem", fontSize: "0.85rem" }}>
                      {entry.reviewer}
                    </strong>{" "}
                    <span className="mono" style={{ fontSize: "0.78rem" }}>
                      ({entry.decision_id})
                    </span>
                  </div>
                  <span className="metric-label">
                    {new Date(entry.decided_at).toLocaleString()} · auto_send=false
                  </span>
                </div>
                {entry.reviewer_notes && (
                  <div style={{ fontSize: "0.84rem", color: "var(--text-secondary)", marginTop: "0.25rem" }}>
                    {entry.reviewer_notes}
                  </div>
                )}
              </div>
            ))}
        </div>
      )}
    </section>
  );
}
