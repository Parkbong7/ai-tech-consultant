import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { API_URLS } from "../api/client";
import { knowledgeBrainApi } from "../api/knowledgeBrainApi";
import { systemApi, type AllServiceHealth } from "../api/systemApi";
import { ErrorAlert, LoadingState, StatusBadge } from "../components";
import type { EvalRunReport, KnowledgeStatsResponse } from "../types/api";

function latestTaskRuns(runs: EvalRunReport[]) {
  const byTask: Record<string, EvalRunReport> = {};
  for (const run of runs) {
    if (run.execution_mode !== "live_http") continue;
    for (const taskKey of Object.keys(run.tasks)) {
      if (!byTask[taskKey]) {
        byTask[taskKey] = run;
      }
    }
  }
  return byTask;
}

export function DashboardPage() {
  const [health, setHealth] = useState<AllServiceHealth | null>(null);
  const [stats, setStats] = useState<KnowledgeStatsResponse | null>(null);
  const [evalRuns, setEvalRuns] = useState<EvalRunReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [statsError, setStatsError] = useState<string | null>(null);
  const [evalError, setEvalError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setStatsError(null);
    setEvalError(null);

    const [healthRes, statsRes, evalsRes] = await Promise.allSettled([
      systemApi.getAllServiceHealth(),
      knowledgeBrainApi.getStats(),
      systemApi.getEvaluationRuns(),
    ]);

    if (healthRes.status === "fulfilled") {
      setHealth(healthRes.value);
    }
    if (statsRes.status === "fulfilled") {
      setStats(statsRes.value);
    } else {
      setStats(null);
      setStatsError(
        statsRes.reason instanceof Error
          ? statsRes.reason.message
          : "Knowledge Brain stats unavailable.",
      );
    }
    if (evalsRes.status === "fulfilled") {
      setEvalRuns(evalsRes.value);
    } else {
      setEvalError(
        evalsRes.reason instanceof Error
          ? evalsRes.reason.message
          : "Failed to read saved evaluation runs.",
      );
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const latestByTask = latestTaskRuns(evalRuns);

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">AI Tech Consultant Dashboard</h1>
          <p className="page-subtitle">
            Live service health, Knowledge Brain corpus metrics, and saved benchmark telemetry.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadDashboard()}
          disabled={loading}
        >
          {loading ? "Refreshing..." : "Refresh Status"}
        </button>
      </div>

      {/* Service Health Indicators */}
      <section>
        <div className="card-header">
          <h2 className="card-title">Service Health Indicators</h2>
          <span className="metric-label">Configured via VITE_* environment URLs</span>
        </div>
        {loading && !health ? (
          <LoadingState lines={2} label="Checking service health" />
        ) : (
          <div className="grid-3">
            <div className="card">
              <div className="card-header">
                <span className="card-title">Knowledge Brain</span>
                <StatusBadge
                  variant={
                    health?.knowledgeBrain.reachable && health.knowledgeBrain.data?.status === "ok"
                      ? "ok"
                      : health?.knowledgeBrain.reachable
                        ? "warn"
                        : "err"
                  }
                  label={
                    health?.knowledgeBrain.reachable
                      ? health.knowledgeBrain.data?.status.toUpperCase() ?? "OK"
                      : "OFFLINE"
                  }
                />
              </div>
              <div className="metric-label mono">{API_URLS.knowledgeBrain}</div>
              {health?.knowledgeBrain.reachable && health.knowledgeBrain.data ? (
                <div style={{ marginTop: "0.75rem", fontSize: "0.83rem", color: "var(--text-secondary)" }}>
                  <div>LLM: {health.knowledgeBrain.data.llm_provider}</div>
                  <div>Embeddings: {health.knowledgeBrain.data.embedding_provider}</div>
                  <div>Chunks: {health.knowledgeBrain.data.vector_store.chunk_count.toLocaleString()}</div>
                </div>
              ) : (
                <div style={{ marginTop: "0.75rem", fontSize: "0.82rem", color: "var(--status-err)" }}>
                  {health?.knowledgeBrain.error ?? "Service unreachable"}
                </div>
              )}
            </div>

            <div className="card">
              <div className="card-header">
                <span className="card-title">Inbox Agent</span>
                <StatusBadge
                  variant={
                    health?.inboxAgent.reachable && health.inboxAgent.data?.status === "ok"
                      ? "ok"
                      : health?.inboxAgent.reachable
                        ? "warn"
                        : "err"
                  }
                  label={
                    health?.inboxAgent.reachable
                      ? health.inboxAgent.data?.status.toUpperCase() ?? "OK"
                      : "OFFLINE"
                  }
                />
              </div>
              <div className="metric-label mono">{API_URLS.inboxAgent}</div>
              {health?.inboxAgent.reachable && health.inboxAgent.data ? (
                <div style={{ marginTop: "0.75rem", fontSize: "0.83rem", color: "var(--text-secondary)" }}>
                  <div>
                    Upstream KB:{" "}
                    {health.inboxAgent.data.knowledgeBrain.reachable
                      ? health.inboxAgent.data.knowledgeBrain.status
                      : "unreachable"}
                  </div>
                  <div>
                    KB Chunks:{" "}
                    {health.inboxAgent.data.knowledgeBrain.chunkCount?.toLocaleString() ?? "N/A"}
                  </div>
                </div>
              ) : (
                <div style={{ marginTop: "0.75rem", fontSize: "0.82rem", color: "var(--status-err)" }}>
                  {health?.inboxAgent.error ?? "Service unreachable"}
                </div>
              )}
            </div>

            <div className="card">
              <div className="card-header">
                <span className="card-title">Meeting-to-Scope</span>
                <StatusBadge
                  variant={
                    health?.meetingToScope.reachable && health.meetingToScope.data?.status === "ok"
                      ? "ok"
                      : health?.meetingToScope.reachable
                        ? "warn"
                        : "err"
                  }
                  label={
                    health?.meetingToScope.reachable
                      ? health.meetingToScope.data?.status.toUpperCase() ?? "OK"
                      : "OFFLINE"
                  }
                />
              </div>
              <div className="metric-label mono">{API_URLS.meetingToScope}</div>
              {health?.meetingToScope.reachable && health.meetingToScope.data ? (
                <div style={{ marginTop: "0.75rem", fontSize: "0.83rem", color: "var(--text-secondary)" }}>
                  <div>
                    Upstream KB:{" "}
                    {health.meetingToScope.data.knowledge_brain.reachable
                      ? health.meetingToScope.data.knowledge_brain.status
                      : "unreachable"}
                  </div>
                  <div>
                    KB Chunks:{" "}
                    {health.meetingToScope.data.knowledge_brain.chunk_count?.toLocaleString() ?? "N/A"}
                  </div>
                </div>
              ) : (
                <div style={{ marginTop: "0.75rem", fontSize: "0.82rem", color: "var(--status-err)" }}>
                  {health?.meetingToScope.error ?? "Service unreachable"}
                </div>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Knowledge Base Statistics */}
      <section>
        <div className="card-header">
          <h2 className="card-title">Knowledge Base Statistics</h2>
          <span className="metric-label">Live from GET /api/knowledge/stats</span>
        </div>
        {statsError ? (
          <ErrorAlert title="Knowledge Brain Stats Unavailable" message={statsError} />
        ) : !stats ? (
          <LoadingState lines={2} label="Loading knowledge base statistics" />
        ) : (
          <div className="grid-4">
            <div className="card">
              <div className="metric-label">Scraped Articles</div>
              <div className="metric-value">{stats.scraped_articles_count.toLocaleString()}</div>
            </div>
            <div className="card">
              <div className="metric-label">Indexed Articles (ChromaDB)</div>
              <div className="metric-value">{stats.indexed_articles_count.toLocaleString()}</div>
            </div>
            <div className="card">
              <div className="metric-label">Indexed Chunks</div>
              <div className="metric-value">{stats.indexed_chunks_count.toLocaleString()}</div>
            </div>
            <div className="card">
              <div className="metric-label">Expert Feedback Records</div>
              <div className="metric-value">{stats.feedback_count.toLocaleString()}</div>
            </div>
          </div>
        )}
      </section>

      {/* Three Agents Overview */}
      <section>
        <div className="card-header">
          <h2 className="card-title">Independent AI Modules</h2>
        </div>
        <div className="grid-3">
          <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <span className="card-title">1. Knowledge Brain</span>
              <StatusBadge variant="violet" label="Python · FastAPI" />
            </div>
            <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--text-muted)", lineHeight: 1.5 }}>
              Semantic RAG retrieval over scraped Brilliant Directories docs using local MiniLM
              embeddings, ChromaDB, strict source citations, and expert feedback persistence.
            </p>
            <div style={{ marginTop: "auto", paddingTop: "0.35rem" }}>
              <Link to="/knowledge" className="btn btn-primary">
                Open Knowledge Brain
              </Link>
            </div>
          </div>

          <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <span className="card-title">2. Inbox Agent</span>
              <StatusBadge variant="neutral" label="TypeScript · Node" />
            </div>
            <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--text-muted)", lineHeight: 1.5 }}>
              Triages incoming support emails, detects prompt injections, retrieves verified docs
              from Knowledge Brain, and drafts approval-gated customer replies.
            </p>
            <div style={{ marginTop: "auto", paddingTop: "0.35rem" }}>
              <Link to="/inbox" className="btn btn-secondary">
                Open Inbox Agent
              </Link>
            </div>
          </div>

          <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <span className="card-title">3. Meeting-to-Scope</span>
              <StatusBadge variant="neutral" label="Python · Multi-Agent" />
            </div>
            <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--text-muted)", lineHeight: 1.5 }}>
              Runs Requirement Analyst, Product Researcher, Scope Estimator, Proposal Writer, and
              Follow-up Scope Change Detection behind mandatory human approval.
            </p>
            <div style={{ marginTop: "auto", paddingTop: "0.35rem" }}>
              <Link to="/scope" className="btn btn-secondary">
                Open Meeting-to-Scope
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Recent Evaluation Results */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Latest Live Evaluation Summary</h2>
            <div className="metric-label">
              Measured from saved artifacts in tests/evals/results/ · Claude status: Not Run
              (credentials unavailable)
            </div>
          </div>
          <Link to="/evaluations" className="btn btn-secondary">
            View Evaluations
          </Link>
        </div>

        {evalError ? (
          <ErrorAlert title="Evaluation Artifacts Unavailable" message={evalError} />
        ) : Object.keys(latestByTask).length === 0 ? (
          <div className="metric-label">No saved live evaluation JSON artifacts found yet.</div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Module</th>
                  <th>Model</th>
                  <th>Executed / Total</th>
                  <th>Pass Rate</th>
                  <th>P50 Latency</th>
                  <th>Artifact</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(latestByTask).map(([taskKey, run]) => {
                  const summary = run.tasks[taskKey];
                  if (!summary) return null;
                  return (
                    <tr key={`${taskKey}-${run.run_id}`}>
                      <td>{taskKey}</td>
                      <td>
                        <span className="badge badge-violet">
                          {run.provider} / {run.model}
                        </span>
                      </td>
                      <td>
                        {summary.executed_successfully} / {summary.total_cases}
                      </td>
                      <td>
                        <StatusBadge
                          variant={
                            summary.pass_rate >= 0.8
                              ? "ok"
                              : summary.pass_rate >= 0.6
                                ? "warn"
                                : "err"
                          }
                          label={`${(summary.pass_rate * 100).toFixed(1)}%`}
                        />
                      </td>
                      <td>
                        {summary.latency.p50_ms !== null
                          ? `${summary.latency.p50_ms.toFixed(0)} ms`
                          : "N/A"}
                      </td>
                      <td className="mono">{run.fileName ?? run.run_id}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
