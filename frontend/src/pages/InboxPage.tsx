import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { inboxApi } from "../api/inboxApi";
import { ErrorAlert, LoadingState, StatusBadge, type BadgeVariant } from "../components";
import type {
  EmailCategory,
  InboxFeedbackRecord,
  InboxFeedbackStatsResponse,
  ProcessEmailResponse,
  SampleEmailRecord,
  TriageResult,
} from "../types/api";
import {
  buildInboxFeedbackPayload,
  type ReviewerDecisionMode,
} from "../utils/inboxHelpers";

const CATEGORY_OPTIONS: Array<{ value: "all" | EmailCategory; label: string }> = [
  { value: "all", label: "All Categories" },
  { value: "product_how_to", label: "Product How-To" },
  { value: "account_billing", label: "Account & Billing" },
  { value: "bug_incident", label: "Bug / Incident" },
  { value: "sales_scoping", label: "Sales & Scoping" },
  { value: "feature_request", label: "Feature Request" },
  { value: "spam", label: "Spam" },
  { value: "other", label: "Other" },
];

type HumanDecisionState = "unreviewed" | "approved" | "edited" | "rejected";

function priorityBadgeVariant(priority: string): BadgeVariant {
  if (priority === "urgent") return "err";
  if (priority === "high") return "warn";
  if (priority === "medium") return "violet";
  return "neutral";
}

function draftStatusVariant(status: string): BadgeVariant {
  if (status === "pending_human_approval") return "violet";
  if (status === "skipped_spam_or_irrelevant") return "neutral";
  if (status === "insufficient_evidence_clarification") return "warn";
  return "err";
}

export function InboxPage() {
  const [samples, setSamples] = useState<SampleEmailRecord[]>([]);
  const [loadingSamples, setLoadingSamples] = useState(true);
  const [samplesError, setSamplesError] = useState<string | null>(null);

  const [categoryFilter, setCategoryFilter] = useState<"all" | EmailCategory>("all");
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [triageByEmail, setTriageByEmail] = useState<Record<string, TriageResult>>({});
  const [processByEmail, setProcessByEmail] = useState<Record<string, ProcessEmailResponse>>({});
  const [editedDrafts, setEditedDrafts] = useState<Record<string, string>>({});
  const [comments, setComments] = useState<Record<string, string>>({});
  const [humanDecisions, setHumanDecisions] = useState<Record<string, HumanDecisionState>>({});
  const [savedFeedbackByEmail, setSavedFeedbackByEmail] = useState<
    Record<string, InboxFeedbackRecord>
  >({});
  const [feedbackStats, setFeedbackStats] = useState<InboxFeedbackStatsResponse | null>(null);

  const [runningAction, setRunningAction] = useState<"triage" | "process" | "feedback" | null>(null);
  const [submittingMode, setSubmittingMode] = useState<ReviewerDecisionMode | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [lastSubmittedNoteByEmail, setLastSubmittedNoteByEmail] = useState<
    Record<string, { mode: ReviewerDecisionMode; textModified: boolean }>
  >({});

  const loadInitialData = useCallback(async () => {
    setLoadingSamples(true);
    setSamplesError(null);
    try {
      const [samplesRes, statsRes] = await Promise.allSettled([
        inboxApi.getSampleEmails(),
        inboxApi.getFeedbackStats(),
      ]);

      if (samplesRes.status === "fulfilled") {
        setSamples(samplesRes.value.emails);
        setSelectedId((prev) => prev ?? samplesRes.value.emails[0]?.id ?? null);
      } else {
        setSamplesError(
          samplesRes.reason instanceof Error
            ? samplesRes.reason.message
            : "Failed to load sample emails from GET /api/inbox/samples.",
        );
      }

      if (statsRes.status === "fulfilled") {
        setFeedbackStats(statsRes.value);
      }
    } finally {
      setLoadingSamples(false);
    }
  }, []);

  useEffect(() => {
    void loadInitialData();
  }, [loadInitialData]);

  const filteredSamples = useMemo(() => {
    const query = searchTerm.trim().toLowerCase();
    return samples.filter((email) => {
      if (categoryFilter !== "all" && email.expectedCategory !== categoryFilter) {
        return false;
      }
      if (!query) return true;
      return (
        email.id.toLowerCase().includes(query) ||
        email.sender.toLowerCase().includes(query) ||
        email.subject.toLowerCase().includes(query)
      );
    });
  }, [samples, categoryFilter, searchTerm]);

  const selectedEmail = useMemo(
    () => samples.find((item) => item.id === selectedId) ?? null,
    [samples, selectedId],
  );

  const activeProcess = selectedEmail ? processByEmail[selectedEmail.id] : undefined;
  const activeTriage =
    activeProcess?.triage ?? (selectedEmail ? triageByEmail[selectedEmail.id] : undefined);
  const activeDraft = activeProcess?.draft;
  const activeDecision = selectedEmail
    ? humanDecisions[selectedEmail.id] ?? "unreviewed"
    : "unreviewed";

  async function handleRunTriage() {
    if (!selectedEmail) return;
    setRunningAction("triage");
    setActionError(null);
    try {
      const triage = await inboxApi.triageEmail({
        id: selectedEmail.id,
        sender: selectedEmail.sender,
        subject: selectedEmail.subject,
        body: selectedEmail.body,
      });
      setTriageByEmail((prev) => ({ ...prev, [selectedEmail.id]: triage }));
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : "Failed to run POST /api/inbox/triage.",
      );
    } finally {
      setRunningAction(null);
    }
  }

  async function handleRunProcess() {
    if (!selectedEmail) return;
    setRunningAction("process");
    setActionError(null);
    setFeedbackError(null);
    try {
      const processed = await inboxApi.processEmail({
        id: selectedEmail.id,
        sender: selectedEmail.sender,
        subject: selectedEmail.subject,
        body: selectedEmail.body,
      });
      setProcessByEmail((prev) => ({ ...prev, [selectedEmail.id]: processed }));
      setTriageByEmail((prev) => ({ ...prev, [selectedEmail.id]: processed.triage }));
      setEditedDrafts((prev) => ({
        ...prev,
        [selectedEmail.id]: processed.draft.replyBody ?? "",
      }));
      // Reset any prior human review record for this email since a fresh draft was generated.
      setHumanDecisions((prev) => {
        const next = { ...prev };
        delete next[selectedEmail.id];
        return next;
      });
      setSavedFeedbackByEmail((prev) => {
        const next = { ...prev };
        delete next[selectedEmail.id];
        return next;
      });
      setLastSubmittedNoteByEmail((prev) => {
        const next = { ...prev };
        delete next[selectedEmail.id];
        return next;
      });
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : "Failed to run POST /api/inbox/process.",
      );
    } finally {
      setRunningAction(null);
    }
  }

  async function submitReviewerDecision(
    event: FormEvent | null,
    mode: ReviewerDecisionMode,
  ) {
    if (event) event.preventDefault();
    if (!selectedEmail || !activeTriage || !activeDraft) {
      setFeedbackError("Cannot submit feedback until triage and draft generation have completed.");
      return;
    }

    const built = buildInboxFeedbackPayload({
      emailId: selectedEmail.id,
      category: activeTriage.category,
      draft: activeDraft,
      editedDraftText: editedDrafts[selectedEmail.id] ?? "",
      commentText: comments[selectedEmail.id] ?? "",
      mode,
    });

    if (!built.ok) {
      setFeedbackError(built.error);
      return;
    }

    setRunningAction("feedback");
    setSubmittingMode(mode);
    setActionError(null);
    setFeedbackError(null);

    try {
      const record = await inboxApi.submitFeedback(built.payload);
      setSavedFeedbackByEmail((prev) => ({ ...prev, [selectedEmail.id]: record }));
      setHumanDecisions((prev) => ({ ...prev, [selectedEmail.id]: mode }));
      setLastSubmittedNoteByEmail((prev) => ({
        ...prev,
        [selectedEmail.id]: { mode, textModified: built.textModified },
      }));

      try {
        const stats = await inboxApi.getFeedbackStats();
        setFeedbackStats(stats);
      } catch (statsError) {
        setFeedbackError(
          statsError instanceof Error
            ? `Decision ${record.feedbackId} saved, but failed to refresh stats: ${statsError.message}`
            : `Decision ${record.feedbackId} saved, but failed to refresh feedback statistics.`,
        );
      }
    } catch (error) {
      setFeedbackError(
        error instanceof Error
          ? error.message
          : "Failed to persist feedback to POST /api/inbox/feedback.",
      );
    } finally {
      setRunningAction(null);
      setSubmittingMode(null);
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Inbox Agent</h1>
          <p className="page-subtitle">
            Review sample emails, generate KB-grounded AI drafts, and log mandatory human decisions.
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
          <StatusBadge variant="warn" label="Sending Disabled · Human Approval Mandatory" />
          {feedbackStats && (
            <StatusBadge
              variant="violet"
              label={`Reviewed: ${feedbackStats.totalFeedbackCount} · Correction Rate: ${(feedbackStats.overallCorrectionRate * 100).toFixed(0)}%`}
            />
          )}
        </div>
      </div>

      {samplesError && <ErrorAlert title="Inbox Agent Unavailable" message={samplesError} />}

      <div className="split-pane">
        {/* Left: 55 Sample Emails Queue */}
        <aside className="card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <div className="card-header" style={{ marginBottom: 0 }}>
            <h2 className="card-title">Sample Inbox ({filteredSamples.length} / {samples.length})</h2>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ fontSize: "0.75rem", padding: "0.28rem 0.55rem" }}
              onClick={() => void loadInitialData()}
              disabled={loadingSamples}
            >
              Reload
            </button>
          </div>

          <input
            className="input"
            placeholder="Search ID, sender, or subject..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />

          <select
            aria-label="Filter by category"
            className="select"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value as "all" | EmailCategory)}
          >
            {CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          {loadingSamples ? (
            <LoadingState lines={5} label="Loading sample emails" />
          ) : filteredSamples.length === 0 ? (
            <div className="metric-label">No sample emails match the current filter.</div>
          ) : (
            <div className="list-scroll">
              {filteredSamples.map((email) => {
                const aiResult = triageByEmail[email.id];
                const decision = humanDecisions[email.id] ?? "unreviewed";
                const categoryLabel = aiResult ? aiResult.category : email.expectedCategory;
                const priorityLabel = aiResult ? aiResult.priority : email.expectedPriority;

                return (
                  <button
                    key={email.id}
                    type="button"
                    className={`email-list-item ${email.id === selectedId ? "selected" : ""}`}
                    onClick={() => {
                      setSelectedId(email.id);
                      setActionError(null);
                      setFeedbackError(null);
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                      <span className="mono" style={{ color: "var(--text-muted)" }}>
                        {email.id}
                      </span>
                      <div style={{ display: "flex", gap: "0.3rem", alignItems: "center" }}>
                        <StatusBadge
                          variant={priorityBadgeVariant(priorityLabel)}
                          label={priorityLabel}
                        />
                        <StatusBadge
                          variant={
                            decision === "approved"
                              ? "ok"
                              : decision === "edited"
                                ? "violet"
                                : decision === "rejected"
                                  ? "err"
                                  : aiResult
                                    ? "warn"
                                    : "neutral"
                          }
                          label={
                            decision !== "unreviewed"
                              ? `Human: ${decision}`
                              : aiResult
                                ? "AI Triaged"
                                : "Pending"
                          }
                        />
                      </div>
                    </div>
                    <div style={{ fontWeight: 600, fontSize: "0.84rem", lineHeight: 1.3 }}>
                      {email.subject}
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.75rem", color: "var(--text-muted)" }}>
                      <span>{email.sender}</span>
                      <span>{categoryLabel}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </aside>

        {/* Right: Email Viewer, AI Suggestions & Human Decision */}
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          {!selectedEmail ? (
            <div className="card">
              <div className="card-title">Select an email to inspect</div>
              <p className="page-subtitle">
                Choose any customer email from the left panel to view its body, run AI triage, generate a KB-grounded reply draft, and submit human feedback.
              </p>
            </div>
          ) : (
            <>
              {/* Original Customer Email */}
              <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
                <div className="card-header" style={{ marginBottom: 0 }}>
                  <div>
                    <div className="mono" style={{ color: "var(--text-muted)" }}>
                      {selectedEmail.id} · From: {selectedEmail.sender}
                    </div>
                    <h2 className="card-title" style={{ marginTop: "0.2rem", fontSize: "1.1rem" }}>
                      {selectedEmail.subject}
                    </h2>
                  </div>
                  <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      disabled={runningAction !== null}
                      onClick={() => void handleRunTriage()}
                    >
                      {runningAction === "triage" ? "Triaging..." : "Run Triage"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={runningAction !== null}
                      onClick={() => void handleRunProcess()}
                    >
                      {runningAction === "process" ? "Generating Draft..." : "Triage & Generate Draft"}
                    </button>
                  </div>
                </div>

                <div className="card-elevated answer-prose" style={{ fontSize: "0.88rem" }}>
                  {selectedEmail.body}
                </div>

                <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap", alignItems: "center" }}>
                  <span className="metric-label">Dataset Benchmark Labels:</span>
                  <StatusBadge variant="neutral" label={`Category: ${selectedEmail.expectedCategory}`} />
                  <StatusBadge variant="neutral" label={`Priority: ${selectedEmail.expectedPriority}`} />
                  <StatusBadge
                    variant="neutral"
                    label={`Escalation Expected: ${String(selectedEmail.expectedHumanAttention)}`}
                  />
                </div>
              </section>

              {actionError && <ErrorAlert title="Inbox Action Error" message={actionError} />}
              {(runningAction === "triage" || runningAction === "process") && (
                <LoadingState
                  lines={4}
                  label={
                    runningAction === "process"
                      ? "Running Triage -> Knowledge Brain Search -> Grounded Draft"
                      : "Classifying Customer Email & Extracting Queries"
                  }
                  detail="Evaluating prompt-injection guards, escalation requirements, and Knowledge Brain evidence..."
                />
              )}

              {/* AI Triage Classification Card */}
              {activeTriage && (
                <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
                  <div className="card-header" style={{ marginBottom: 0 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                      <h3 className="card-title">AI Triage Suggestion</h3>
                      <StatusBadge variant="violet" label={`${activeTriage.provider} · ${activeTriage.model}`} />
                    </div>
                    <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                      <StatusBadge variant="violet" label={activeTriage.category} />
                      <StatusBadge variant={priorityBadgeVariant(activeTriage.priority)} label={activeTriage.priority} />
                      <StatusBadge
                        variant={activeTriage.isRelevant ? "ok" : "neutral"}
                        label={activeTriage.isRelevant ? "Relevant" : "Not Relevant / Spam"}
                      />
                      <StatusBadge
                        variant={activeTriage.requiresHumanAttention ? "warn" : "ok"}
                        label={activeTriage.requiresHumanAttention ? "Human Review Required" : "No Urgent Escalation"}
                      />
                    </div>
                  </div>

                  <div style={{ fontSize: "0.87rem", color: "var(--text-secondary)" }}>
                    <strong>Intent &amp; Reasoning:</strong> {activeTriage.intent}
                  </div>
                  {activeTriage.escalationReason && (
                    <div className="alert alert-warn">
                      <strong>Escalation Reason:</strong> {activeTriage.escalationReason}
                    </div>
                  )}
                  {activeTriage.searchQueries.length > 0 && (
                    <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap", alignItems: "center" }}>
                      <span className="metric-label">Knowledge Brain Search Queries:</span>
                      {activeTriage.searchQueries.map((q) => (
                        <StatusBadge key={q} variant="neutral" label={q} />
                      ))}
                    </div>
                  )}
                </section>
              )}

              {/* AI Draft + Human Reviewer Decision Panel */}
              {activeDraft && (
                <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
                  <div className="card-header" style={{ marginBottom: 0 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                      <h3 className="card-title">AI Reply Draft &amp; Human Review</h3>
                      <StatusBadge variant={draftStatusVariant(activeDraft.status)} label={activeDraft.status} />
                      <StatusBadge
                        variant={activeDraft.grounded ? "ok" : "warn"}
                        label={activeDraft.grounded ? `Grounded · ${activeDraft.confidence}` : "Not Grounded"}
                      />
                    </div>
                    <StatusBadge
                      variant={
                        activeDecision === "approved"
                          ? "ok"
                          : activeDecision === "edited"
                            ? "violet"
                            : activeDecision === "rejected"
                              ? "err"
                              : "neutral"
                      }
                      label={`Human Decision: ${activeDecision.toUpperCase()}`}
                    />
                  </div>

                  <div className="alert alert-warn">
                    <strong>Sending Not Implemented:</strong> Auto-send is disabled (`requiresHumanApproval:{" "}
                    {String(activeDraft.requiresHumanApproval)}`). Review AI suggestions below and record
                    your explicit decision via feedback.
                  </div>

                  {activeDraft.status === "skipped_spam_or_irrelevant" ? (
                    <div className="card-elevated">
                      <strong>No Draft Generated:</strong> Classified as spam or irrelevant. No customer reply should be sent.
                    </div>
                  ) : (
                    <form
                      onSubmit={(e) => void submitReviewerDecision(e, "edited")}
                      style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}
                    >
                      <div>
                        <label className="metric-label">
                          Draft Subject: <span style={{ color: "var(--text-primary)" }}>{activeDraft.subject}</span>
                        </label>
                      </div>

                      <div>
                        <label className="metric-label">Editable Reply Body (Human Reviewer Workspace)</label>
                        <textarea
                          className="textarea"
                          style={{ minHeight: "170px" }}
                          value={editedDrafts[selectedEmail.id] ?? ""}
                          onChange={(e) => {
                            if (feedbackError) setFeedbackError(null);
                            setEditedDrafts((prev) => ({
                              ...prev,
                              [selectedEmail.id]: e.target.value,
                            }));
                          }}
                        />
                      </div>

                      <div>
                        <label className="metric-label">Reviewer Notes / Reason (Optional)</label>
                        <input
                          className="input"
                          placeholder="Why approved, edited, or rejected..."
                          value={comments[selectedEmail.id] ?? ""}
                          onChange={(e) => {
                            if (feedbackError) setFeedbackError(null);
                            setComments((prev) => ({
                              ...prev,
                              [selectedEmail.id]: e.target.value,
                            }));
                          }}
                        />
                      </div>

                      {feedbackError && (
                        <ErrorAlert title="Feedback Submission Error" message={feedbackError} />
                      )}

                      {runningAction === "feedback" && (
                        <LoadingState
                          lines={2}
                          label={`Saving ${submittingMode ? submittingMode.toUpperCase() : "HUMAN"} decision...`}
                          detail="Persisting review record to Inbox Agent and refreshing category statistics (auto-send remains disabled)."
                        />
                      )}

                      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", justifyContent: "flex-end" }}>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          disabled={runningAction !== null}
                          onClick={() => void submitReviewerDecision(null, "rejected")}
                        >
                          {runningAction === "feedback" && submittingMode === "rejected"
                            ? "Rejecting..."
                            : "Reject Draft"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          disabled={runningAction !== null || !activeDraft.replyBody}
                          onClick={() => void submitReviewerDecision(null, "approved")}
                        >
                          {runningAction === "feedback" && submittingMode === "approved"
                            ? "Approving..."
                            : "Approve Unchanged"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-primary"
                          disabled={runningAction !== null}
                          onClick={() => void submitReviewerDecision(null, "edited")}
                        >
                          {runningAction === "feedback" && submittingMode === "edited"
                            ? "Submitting..."
                            : "Submit Edited Draft"}
                        </button>
                      </div>

                      {savedFeedbackByEmail[selectedEmail.id] && (
                        <div className="alert alert-ok" style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
                          <div>
                            <strong>
                              {savedFeedbackByEmail[selectedEmail.id].approvedUnchanged
                                ? "Approved Unchanged"
                                : humanDecisions[selectedEmail.id] === "rejected"
                                  ? "Draft Rejected"
                                  : "Edited Draft Persisted"}
                              :
                            </strong>{" "}
                            ID <span className="mono">{savedFeedbackByEmail[selectedEmail.id].feedbackId}</span> ·{" "}
                            `approvedUnchanged: {String(savedFeedbackByEmail[selectedEmail.id].approvedUnchanged)}` ·{" "}
                            {new Date(savedFeedbackByEmail[selectedEmail.id].timestamp).toLocaleTimeString()}
                            {lastSubmittedNoteByEmail[selectedEmail.id]?.mode === "edited" &&
                              !lastSubmittedNoteByEmail[selectedEmail.id]?.textModified &&
                              " (submitted as EDITED with text matching AI draft)"}
                          </div>
                          {activeTriage && feedbackStats?.categories?.[activeTriage.category] && (
                            <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                              Category <span className="mono">{activeTriage.category}</span> stats:{" "}
                              {feedbackStats.categories[activeTriage.category]!.totalReviewed} reviewed ·{" "}
                              {feedbackStats.categories[activeTriage.category]!.editedCount} edited ·{" "}
                              Streak {feedbackStats.categories[activeTriage.category]!.consecutiveUnchangedCount}/
                              {feedbackStats.autonomyThreshold} · Trend:{" "}
                              {feedbackStats.categories[activeTriage.category]!.qualityTrend} · Auto-send disabled
                            </div>
                          )}
                        </div>
                      )}
                    </form>
                  )}

                  {/* Knowledge Brain Citations Used */}
                  <div>
                    <div className="metric-label" style={{ marginBottom: "0.45rem" }}>
                      Knowledge Brain Citations ({activeDraft.citations.length})
                    </div>
                    {activeDraft.citations.length === 0 ? (
                      <div className="metric-label">No KB citations attached to this draft.</div>
                    ) : (
                      <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                        {activeDraft.citations.map((cite) => (
                          <div key={`${cite.chunkId}-${cite.articleId}`} className="citation-card">
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                              <a href={cite.sourceUrl} target="_blank" rel="noreferrer" style={{ fontWeight: 600, fontSize: "0.84rem" }}>
                                {cite.title}
                              </a>
                              <StatusBadge variant="neutral" label={`Score ${cite.relevanceScore.toFixed(3)}`} />
                            </div>
                            <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                              {cite.supportingExcerpt}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </>
  );
}
