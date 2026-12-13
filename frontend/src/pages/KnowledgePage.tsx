import { useCallback, useEffect, useState, type FormEvent } from "react";

import { knowledgeBrainApi } from "../api/knowledgeBrainApi";
import { ErrorAlert, LoadingState, StatusBadge } from "../components";
import type { AskResponse, FeedbackRecord } from "../types/api";

interface ConversationEntry {
  id: string;
  question: string;
  response: AskResponse;
  feedbackSubmitted?: FeedbackRecord;
}

const SAMPLE_QUESTIONS = [
  "How do I configure 301 redirects in Brilliant Directories?",
  "How do I import categories via CSV file?",
  "How do I connect a site to Cloudflare with SSL?",
  "What is the SLA payout for AWS us-east-1 outages lasting 17 minutes?",
];

export function KnowledgePage() {
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState(5);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);
  const [entries, setEntries] = useState<ConversationEntry[]>([]);

  const [feedbackEntryId, setFeedbackEntryId] = useState<string | null>(null);
  const [correction, setCorrection] = useState("");
  const [notes, setNotes] = useState("");
  const [approvedByExpert, setApprovedByExpert] = useState(false);
  const [submittingFeedback, setSubmittingFeedback] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);

  const [savedFeedback, setSavedFeedback] = useState<FeedbackRecord[]>([]);
  const [loadingFeedback, setLoadingFeedback] = useState(true);

  const loadFeedback = useCallback(async () => {
    setLoadingFeedback(true);
    try {
      const records = await knowledgeBrainApi.listFeedback();
      setSavedFeedback(records.slice().reverse());
    } catch {
      // Non-blocking on initial mount if backend is offline; Q&A panel shows direct errors.
    } finally {
      setLoadingFeedback(false);
    }
  }, []);

  useEffect(() => {
    void loadFeedback();
  }, [loadFeedback]);

  async function submitQuestion(text: string) {
    const trimmed = text.trim();
    if (!trimmed) return;
    setAsking(true);
    setAskError(null);

    try {
      const response = await knowledgeBrainApi.askQuestion({
        question: trimmed,
        top_k: topK,
      });
      const newEntry: ConversationEntry = {
        id: `${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
        question: trimmed,
        response,
      };
      setEntries((prev) => [newEntry, ...prev]);
      setQuestion("");
    } catch (error) {
      setAskError(
        error instanceof Error ? error.message : "Failed to query Knowledge Brain.",
      );
    } finally {
      setAsking(false);
    }
  }

  function handleAskSubmit(event: FormEvent) {
    event.preventDefault();
    void submitQuestion(question);
  }

  function openFeedbackForm(entry: ConversationEntry) {
    setFeedbackEntryId(entry.id);
    setCorrection(entry.response.answer);
    setNotes("");
    setApprovedByExpert(false);
    setFeedbackError(null);
  }

  async function handleFeedbackSubmit(event: FormEvent, entry: ConversationEntry) {
    event.preventDefault();
    if (!correction.trim()) {
      setFeedbackError("Expert correction or approved answer cannot be blank.");
      return;
    }

    setSubmittingFeedback(true);
    setFeedbackError(null);
    try {
      const saved = await knowledgeBrainApi.submitFeedback({
        question: entry.question,
        generated_answer: entry.response.answer,
        expert_correction: correction.trim(),
        citations: entry.response.citations,
        approved_by_expert: approvedByExpert,
        notes: notes.trim() || null,
      });
      setEntries((prev) =>
        prev.map((item) =>
          item.id === entry.id ? { ...item, feedbackSubmitted: saved } : item,
        ),
      );
      setSavedFeedback((prev) => [saved, ...prev]);
      setFeedbackEntryId(null);
    } catch (error) {
      setFeedbackError(
        error instanceof Error ? error.message : "Failed to submit feedback.",
      );
    } finally {
      setSubmittingFeedback(false);
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Knowledge Brain</h1>
          <p className="page-subtitle">
            Ask Brilliant Directories product questions grounded strictly in retrieved documentation.
          </p>
        </div>
      </div>

      <div className="kb-layout">
        {/* Left: Chat & Grounded Responses */}
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <form onSubmit={handleAskSubmit} className="card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", alignItems: "center" }}>
              <label htmlFor="kb-question" className="metric-label" style={{ flex: 1 }}>
                Question to Knowledge Brain (POST /api/knowledge/ask)
              </label>
              <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                <span className="metric-label">Top K:</span>
                <select
                  aria-label="Top K chunks"
                  className="select"
                  style={{ width: "auto", padding: "0.3rem 0.55rem" }}
                  value={topK}
                  onChange={(e) => setTopK(Number(e.target.value))}
                >
                  <option value={3}>3</option>
                  <option value={5}>5</option>
                  <option value={8}>8</option>
                </select>
              </div>
            </div>

            <textarea
              id="kb-question"
              className="textarea"
              placeholder="Ask a Brilliant Directories configuration, migration, or feature question..."
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
              <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                {SAMPLE_QUESTIONS.map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    className="btn btn-secondary"
                    style={{ fontSize: "0.74rem", padding: "0.32rem 0.6rem" }}
                    onClick={() => void submitQuestion(sample)}
                    disabled={asking}
                  >
                    {sample.length > 42 ? `${sample.slice(0, 42)}...` : sample}
                  </button>
                ))}
              </div>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={asking || !question.trim()}
              >
                {asking ? "Querying Knowledge Brain..." : "Ask Question"}
              </button>
            </div>
          </form>

          {askError && <ErrorAlert title="Knowledge Brain Request Failed" message={askError} />}
          {asking && (
            <LoadingState
              lines={4}
              label="Searching Knowledge Brain & Generating Grounded Answer"
              detail="Retrieving relevant Brilliant Directories chunks from ChromaDB and synthesizing cited answer..."
            />
          )}

          {entries.length === 0 && !asking ? (
            <div className="card">
              <div className="card-title">No questions asked in this session yet</div>
              <p className="page-subtitle">
                Enter a question or select one of the sample prompts above to test grounded RAG answers,
                real citations, and insufficient-evidence fallback behavior.
              </p>
            </div>
          ) : (
            <div className="chat-feed">
              {entries.map((entry) => {
                const { response } = entry;
                const isInsufficient = response.insufficient_evidence || !response.grounded;

                return (
                  <div key={entry.id} className="chat-msg assistant" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
                    <div className="chat-msg user" style={{ padding: "0.75rem 0.9rem" }}>
                      <div className="metric-label">Question</div>
                      <div style={{ marginTop: "0.2rem", fontWeight: 500 }}>{entry.question}</div>
                    </div>

                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
                      <div style={{ display: "flex", gap: "0.45rem", alignItems: "center", flexWrap: "wrap" }}>
                        <StatusBadge
                          variant={isInsufficient ? "warn" : "ok"}
                          label={isInsufficient ? "Insufficient Evidence" : "Evidence Grounded"}
                        />
                        <StatusBadge
                          variant="violet"
                          label={`${response.provider} · ${response.model}`}
                        />
                      </div>

                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ fontSize: "0.78rem", padding: "0.35rem 0.65rem" }}
                        onClick={() => openFeedbackForm(entry)}
                      >
                        {entry.feedbackSubmitted ? "Feedback Saved" : "Submit Expert Feedback"}
                      </button>
                    </div>

                    {isInsufficient && (
                      <div className="alert alert-warn">
                        <strong>Insufficient Knowledge Base Evidence:</strong> The retrieved articles did
                        not contain enough grounded evidence to confirm this answer. Do not assume
                        unsupported features.
                      </div>
                    )}

                    <div className="answer-prose">{response.answer}</div>

                    {/* Citations */}
                    <div>
                      <div className="metric-label" style={{ marginBottom: "0.45rem" }}>
                        Source Citations ({response.citations.length})
                      </div>
                      {response.citations.length === 0 ? (
                        <div className="metric-label">No verified source citations returned.</div>
                      ) : (
                        <div style={{ display: "flex", flexDirection: "column", gap: "0.55rem" }}>
                          {response.citations.map((cite) => (
                            <div key={`${cite.chunk_id}-${cite.article_id}`} className="citation-card">
                              <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
                                <a href={cite.source_url} target="_blank" rel="noreferrer" style={{ fontWeight: 600, fontSize: "0.86rem" }}>
                                  {cite.title}
                                </a>
                                <StatusBadge
                                  variant="neutral"
                                  label={`Score ${cite.relevance_score.toFixed(3)}`}
                                />
                              </div>
                              <div className="mono" style={{ color: "var(--text-muted)", wordBreak: "break-all" }}>
                                {cite.source_url}
                              </div>
                              <div style={{ fontSize: "0.81rem", color: "var(--text-secondary)", lineHeight: 1.45 }}>
                                {cite.supporting_excerpt}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {entry.feedbackSubmitted && (
                      <div className="alert alert-ok">
                        Saved feedback <span className="mono">{entry.feedbackSubmitted.feedback_id}</span>{" "}
                        ({entry.feedbackSubmitted.status} · trusted_for_retrieval:{" "}
                        {String(entry.feedbackSubmitted.trusted_for_retrieval)})
                      </div>
                    )}

                    {feedbackEntryId === entry.id && (
                      <form
                        onSubmit={(e) => void handleFeedbackSubmit(e, entry)}
                        className="card-elevated"
                        style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}
                      >
                        <div className="card-title" style={{ fontSize: "0.9rem" }}>
                          Human Expert Feedback (POST /api/knowledge/feedback)
                        </div>
                        {feedbackError && <ErrorAlert title="Feedback Error" message={feedbackError} />}
                        <div>
                          <label className="metric-label">Expert Correction / Approved Answer</label>
                          <textarea
                            className="textarea"
                            value={correction}
                            onChange={(e) => setCorrection(e.target.value)}
                          />
                        </div>
                        <div>
                          <label className="metric-label">Notes (Optional)</label>
                          <input
                            className="input"
                            placeholder="Context for why correction was submitted..."
                            value={notes}
                            onChange={(e) => setNotes(e.target.value)}
                          />
                        </div>
                        <label style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.84rem" }}>
                          <input
                            type="checkbox"
                            checked={approvedByExpert}
                            onChange={(e) => setApprovedByExpert(e.target.checked)}
                          />
                          Mark as approved by human expert
                        </label>
                        <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end" }}>
                          <button
                            type="button"
                            className="btn btn-secondary"
                            onClick={() => setFeedbackEntryId(null)}
                          >
                            Cancel
                          </button>
                          <button
                            type="submit"
                            className="btn btn-primary"
                            disabled={submittingFeedback}
                          >
                            {submittingFeedback ? "Saving..." : "Save Feedback"}
                          </button>
                        </div>
                      </form>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Saved Expert Feedback History */}
        <aside className="card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <div className="card-header" style={{ marginBottom: 0 }}>
            <h2 className="card-title">Saved Expert Feedback</h2>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ fontSize: "0.75rem", padding: "0.28rem 0.55rem" }}
              onClick={() => void loadFeedback()}
            >
              Reload
            </button>
          </div>
          <div className="metric-label">
            Persisted in Knowledge Brain feedback store without overwriting trusted index data automatically.
          </div>

          {loadingFeedback ? (
            <LoadingState lines={3} label="Loading saved feedback" />
          ) : savedFeedback.length === 0 ? (
            <div className="metric-label">No feedback records persisted yet.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem", maxHeight: "640px", overflowY: "auto" }}>
              {savedFeedback.map((fb) => (
                <div key={fb.feedback_id} className="citation-card">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                    <span className="mono">{fb.feedback_id}</span>
                    <StatusBadge
                      variant={fb.status === "expert_approved" ? "ok" : "warn"}
                      label={fb.status}
                    />
                  </div>
                  <div style={{ fontWeight: 600, fontSize: "0.82rem" }}>{fb.question}</div>
                  <div style={{ fontSize: "0.79rem", color: "var(--text-secondary)" }}>
                    {fb.expert_correction}
                  </div>
                  <div className="metric-label">
                    trusted_for_retrieval: {String(fb.trusted_for_retrieval)} ·{" "}
                    {new Date(fb.created_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          )}
        </aside>
      </div>
    </>
  );
}
