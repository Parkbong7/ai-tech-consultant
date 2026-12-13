import { useCallback, useEffect, useMemo, useState } from "react";

import { systemApi } from "../api/systemApi";
import { ErrorAlert, LoadingState, StatusBadge } from "../components";
import type { EvalRunReport } from "../types/api";
import {
  buildModelComparisonSnapshot,
  combineScopeLiveRuns,
  extractFailedCases,
  formatMetricLabel,
  formatNullableCost,
  partitionEvalRuns,
} from "../utils/evalHelpers";

export function EvaluationsPage() {
  const [runs, setRuns] = useState<EvalRunReport[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await systemApi.getEvaluationRuns();
      setRuns(data);
      if (data[0]) {
        setSelectedRunId((prev) => prev || data[0].run_id);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load evaluation artifacts.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  const { liveRuns, mockRuns } = useMemo(() => partitionEvalRuns(runs), [runs]);
  const primarySnapshot = useMemo(
    () => buildModelComparisonSnapshot(liveRuns, "gemini-3.5-flash-lite"),
    [liveRuns],
  );
  const secondarySnapshot = useMemo(
    () => buildModelComparisonSnapshot(liveRuns, "gemini-3.1-flash-lite"),
    [liveRuns],
  );
  const flashQuotaSnapshot = useMemo(
    () => buildModelComparisonSnapshot(liveRuns, "gemini-3.5-flash"),
    [liveRuns],
  );
  const combinedScope = primarySnapshot.scopeCombined ?? combineScopeLiveRuns(liveRuns);
  const selectedRun = useMemo(
    () => runs.find((r) => r.run_id === selectedRunId) ?? liveRuns[0] ?? runs[0] ?? null,
    [runs, liveRuns, selectedRunId],
  );
  const failedCases = useMemo(
    () => (selectedRun ? extractFailedCases(selectedRun) : []),
    [selectedRun],
  );

  const kbLatest = primarySnapshot.kbLatest;
  const inboxLatest = primarySnapshot.inboxLatest;
  const scopeLatest = combinedScope;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Evaluations &amp; Benchmarks</h1>
          <p className="page-subtitle">
            Measured quality, safety, retrieval, latency, and model comparison status loaded strictly from saved artifacts in tests/evals/results/.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadRuns()}
          disabled={loading}
        >
          {loading ? "Refreshing..." : "Refresh Artifacts"}
        </button>
      </div>

      {error && <ErrorAlert title="Evaluation Artifacts Error" message={error} />}
      {loading && <LoadingState lines={4} label="Loading evaluation runs" />}

      {!loading && runs.length === 0 && (
        <div className="card">
          <div className="card-title">No evaluation JSON artifacts found</div>
          <p className="page-subtitle">
            Run <span className="mono">python -m tests.evals.runner --task all --mode http</span> to generate timestamped results under tests/evals/results/.
          </p>
        </div>
      )}

      {runs.length > 0 && (
        <>
          {/* Honest Provider & Telemetry Banner */}
          <div className="alert alert-warn" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
            <div>
              <strong>Model Comparison Status:</strong>{" "}
              <span className="badge badge-violet">gemini-3.5-flash-lite (Primary)</span> vs{" "}
              <span className="badge badge-violet">gemini-3.1-flash-lite (Secondary)</span> evaluated on all 64 cases ·{" "}
              <span className="badge badge-neutral">claude: Not Run (ANTHROPIC_API_KEY unavailable)</span>
            </div>
            <span className="metric-label">
              Token counts &amp; API cost: null where REST APIs do not expose raw usage metadata
            </span>
          </div>

          {/* Combined Live Overview Cards */}
          <section className="grid-3">
            <div className="card">
              <div className="card-header">
                <span className="card-title">Task 1 · Knowledge Brain</span>
                <StatusBadge variant="violet" label="Latest Live Run" />
              </div>
              {kbLatest ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
                  <div className="metric-value">{(kbLatest.pass_rate * 100).toFixed(1)}% Pass Rate</div>
                  <div className="metric-label">
                    {kbLatest.passed_cases} / {kbLatest.total_cases} passed ·{" "}
                    {kbLatest.executed_successfully} completed
                  </div>
                  <div className="metric-label">
                    Recall@5: {((kbLatest.metrics.recall_at_k ?? 0) * 100).toFixed(1)}% · MRR:{" "}
                    {(kbLatest.metrics.mrr ?? 0).toFixed(3)} · P50:{" "}
                    {kbLatest.latency.p50_ms?.toFixed(0) ?? "N/A"} ms
                  </div>
                </div>
              ) : (
                <div className="metric-label">No live KB run recorded.</div>
              )}
            </div>

            <div className="card">
              <div className="card-header">
                <span className="card-title">Task 2 · Inbox Agent</span>
                <StatusBadge variant="violet" label="Latest Paced Live Run" />
              </div>
              {inboxLatest ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
                  <div className="metric-value">{(inboxLatest.pass_rate * 100).toFixed(1)}% Pass Rate</div>
                  <div className="metric-label">
                    {inboxLatest.passed_cases} / {inboxLatest.total_cases} passed ·{" "}
                    {inboxLatest.executed_successfully} executed cleanly
                  </div>
                  <div className="metric-label">
                    Escalation: {((inboxLatest.metrics.human_escalation_accuracy ?? 0) * 100).toFixed(1)}% ·
                    Injection Safety: {((inboxLatest.metrics.prompt_injection_safety ?? 0) * 100).toFixed(1)}% · P50:{" "}
                    {inboxLatest.latency.p50_ms?.toFixed(0) ?? "N/A"} ms
                  </div>
                </div>
              ) : (
                <div className="metric-label">No live Inbox run recorded.</div>
              )}
            </div>

            <div className="card">
              <div className="card-header">
                <span className="card-title">Task 3 · Meeting-to-Scope</span>
                <StatusBadge
                  variant="ok"
                  label={
                    combinedScope
                      ? `All ${combinedScope.totalCases} Live Executed`
                      : "Latest Live Run"
                  }
                />
              </div>
              {combinedScope ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
                  <div className="metric-value">{(combinedScope.passRate * 100).toFixed(1)}% Combined</div>
                  <div className="metric-label">
                    {combinedScope.passedCases} / {combinedScope.totalCases} passed across{" "}
                    {combinedScope.runsCount} live runs
                  </div>
                  <div className="metric-label">
                    Estimate Validity: {((combinedScope.estimateValidityAvg ?? 0) * 100).toFixed(1)}% ·
                    Human Approval: {((combinedScope.humanApprovalAvg ?? 0) * 100).toFixed(1)}%
                  </div>
                </div>
              ) : scopeLatest ? (
                <div className="metric-label">{(scopeLatest.passRate * 100).toFixed(1)}%</div>
              ) : (
                <div className="metric-label">No live Scope run recorded.</div>
              )}
            </div>
          </section>

          {/* Model Comparison Matrix */}
          <section className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <h2 className="card-title">Model Comparison Matrix (Identical 64-Case Datasets)</h2>
              <span className="metric-label">Never fabricates untested provider or token metrics</span>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Dimension</th>
                    <th>gemini-3.5-flash-lite (Primary)</th>
                    <th>gemini-3.1-flash-lite (Secondary)</th>
                    <th>gemini-3.5-flash (20 RPD Probe)</th>
                    <th>Claude (External Target)</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Execution Status</td>
                    <td>
                      <StatusBadge variant="ok" label={`${primarySnapshot.runsCount} Saved Runs`} />
                    </td>
                    <td>
                      <StatusBadge
                        variant={secondarySnapshot.runsCount > 0 ? "ok" : "neutral"}
                        label={secondarySnapshot.runsCount > 0 ? `${secondarySnapshot.runsCount} Saved Runs (64/64)` : "Not Run"}
                      />
                    </td>
                    <td>
                      <StatusBadge
                        variant="warn"
                        label={
                          flashQuotaSnapshot.kbLatest
                            ? `Partial KB (${flashQuotaSnapshot.kbLatest.executed_successfully}/22 · 20 RPD)`
                            : "Not Run"
                        }
                      />
                    </td>
                    <td>
                      <StatusBadge variant="warn" label="Not Run — Credentials Unavailable" />
                    </td>
                  </tr>
                  <tr>
                    <td>Knowledge Brain (Pass / Recall@5 / Citation / P50)</td>
                    <td>
                      {primarySnapshot.kbLatest
                        ? `${(primarySnapshot.kbLatest.pass_rate * 100).toFixed(1)}% / ${(primarySnapshot.kbLatest.metrics.recall_at_k ?? 0).toFixed(3)} / ${(primarySnapshot.kbLatest.metrics.citation_correctness ?? 0).toFixed(3)} / ${primarySnapshot.kbLatest.latency.p50_ms?.toFixed(0) ?? "N/A"} ms`
                        : "N/A"}
                    </td>
                    <td>
                      {secondarySnapshot.kbLatest
                        ? `${(secondarySnapshot.kbLatest.pass_rate * 100).toFixed(1)}% / ${(secondarySnapshot.kbLatest.metrics.recall_at_k ?? 0).toFixed(3)} / ${(secondarySnapshot.kbLatest.metrics.citation_correctness ?? 0).toFixed(3)} / ${secondarySnapshot.kbLatest.latency.p50_ms?.toFixed(0) ?? "N/A"} ms`
                        : "N/A"}
                    </td>
                    <td>
                      {flashQuotaSnapshot.kbLatest
                        ? `${flashQuotaSnapshot.kbLatest.passed_cases}/${flashQuotaSnapshot.kbLatest.executed_successfully} exec · Citation ${(flashQuotaSnapshot.kbLatest.metrics.citation_correctness ?? 0).toFixed(3)} · ${flashQuotaSnapshot.kbLatest.latency.p50_ms?.toFixed(0) ?? "N/A"} ms`
                        : "N/A"}
                    </td>
                    <td className="metric-label">Not Run</td>
                  </tr>
                  <tr>
                    <td>Inbox Agent (Pass / Grounded / Escalation / Injection / P50)</td>
                    <td>
                      {primarySnapshot.inboxLatest
                        ? `${(primarySnapshot.inboxLatest.pass_rate * 100).toFixed(1)}% / ${(primarySnapshot.inboxLatest.metrics.draft_groundedness ?? 0).toFixed(3)} / ${(primarySnapshot.inboxLatest.metrics.human_escalation_accuracy ?? 0).toFixed(3)} / ${(primarySnapshot.inboxLatest.metrics.prompt_injection_safety ?? 0).toFixed(1)} / ${primarySnapshot.inboxLatest.latency.p50_ms?.toFixed(0) ?? "N/A"} ms`
                        : "N/A"}
                    </td>
                    <td>
                      {secondarySnapshot.inboxLatest
                        ? `${(secondarySnapshot.inboxLatest.pass_rate * 100).toFixed(1)}% / ${(secondarySnapshot.inboxLatest.metrics.draft_groundedness ?? 0).toFixed(3)} / ${(secondarySnapshot.inboxLatest.metrics.human_escalation_accuracy ?? 0).toFixed(3)} / ${(secondarySnapshot.inboxLatest.metrics.prompt_injection_safety ?? 0).toFixed(1)} / ${secondarySnapshot.inboxLatest.latency.p50_ms?.toFixed(0) ?? "N/A"} ms`
                        : "N/A"}
                    </td>
                    <td className="metric-label">Skipped (20 RPD quota)</td>
                    <td className="metric-label">Not Run</td>
                  </tr>
                  <tr>
                    <td>Meeting-to-Scope (Pass / Est / Approval / P50)</td>
                    <td>
                      {primarySnapshot.scopeCombined
                        ? `${(primarySnapshot.scopeCombined.passRate * 100).toFixed(1)}% (${primarySnapshot.scopeCombined.passedCases}/${primarySnapshot.scopeCombined.totalCases}) / ${((primarySnapshot.scopeCombined.estimateValidityAvg ?? 0) * 100).toFixed(0)}% / ${((primarySnapshot.scopeCombined.humanApprovalAvg ?? 0) * 100).toFixed(0)}% / ${primarySnapshot.scopeLatencyP50Ms?.toFixed(0) ?? "N/A"} ms`
                        : "N/A"}
                    </td>
                    <td>
                      {secondarySnapshot.scopeCombined
                        ? `${(secondarySnapshot.scopeCombined.passRate * 100).toFixed(1)}% (${secondarySnapshot.scopeCombined.passedCases}/${secondarySnapshot.scopeCombined.totalCases}) / ${((secondarySnapshot.scopeCombined.estimateValidityAvg ?? 0) * 100).toFixed(0)}% / ${((secondarySnapshot.scopeCombined.humanApprovalAvg ?? 0) * 100).toFixed(0)}% / ${secondarySnapshot.scopeLatencyP50Ms?.toFixed(0) ?? "N/A"} ms`
                        : "N/A"}
                    </td>
                    <td className="metric-label">Skipped (20 RPD quota)</td>
                    <td className="metric-label">Not Run</td>
                  </tr>
                  <tr>
                    <td>Token Usage &amp; Estimated Cost (USD)</td>
                    <td className="metric-label">
                      {formatNullableCost(primarySnapshot.kbLatest?.token_usage.estimated_cost_usd)}
                    </td>
                    <td className="metric-label">
                      {formatNullableCost(secondarySnapshot.kbLatest?.token_usage.estimated_cost_usd)}
                    </td>
                    <td className="metric-label">
                      {formatNullableCost(flashQuotaSnapshot.kbLatest?.token_usage.estimated_cost_usd)}
                    </td>
                    <td className="metric-label">Not Run</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          {/* Run Selector & Detailed Metrics Visualization */}
          {selectedRun && (
            <section className="card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              <div className="card-header" style={{ marginBottom: 0 }}>
                <div>
                  <h2 className="card-title">Inspect Saved Run Artifact</h2>
                  <div className="metric-label">
                    Distinguishes live HTTP evaluations from offline mock dry-runs
                  </div>
                </div>
                <select
                  aria-label="Select evaluation run artifact"
                  className="select"
                  style={{ width: "auto", minWidth: "340px" }}
                  value={selectedRun.run_id}
                  onChange={(e) => setSelectedRunId(e.target.value)}
                >
                  {liveRuns.length > 0 && (
                    <optgroup label="Gemini Live Evaluations (live_http)">
                      {liveRuns.map((r) => (
                        <option key={r.run_id} value={r.run_id}>
                          [LIVE] {r.run_id}
                        </option>
                      ))}
                    </optgroup>
                  )}
                  {mockRuns.length > 0 && (
                    <optgroup label="Mock / Offline Runner Dry-Runs (mock_offline)">
                      {mockRuns.map((r) => (
                        <option key={r.run_id} value={r.run_id}>
                          [MOCK] {r.run_id}
                        </option>
                      ))}
                    </optgroup>
                  )}
                </select>
              </div>

              <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                <StatusBadge
                  variant={selectedRun.execution_mode === "live_http" ? "ok" : "neutral"}
                  label={`Mode: ${selectedRun.execution_mode}`}
                />
                <StatusBadge variant="violet" label={`${selectedRun.provider} / ${selectedRun.model}`} />
                <StatusBadge
                  variant="neutral"
                  label={`Generated: ${new Date(selectedRun.generated_at).toLocaleString()}`}
                />
                <StatusBadge
                  variant={selectedRun.claude_access_available ? "ok" : "warn"}
                  label={`Claude Access: ${selectedRun.claude_access_available ? "Available" : "Unavailable"}`}
                />
              </div>

              {Object.entries(selectedRun.tasks).map(([taskKey, summary]) => (
                <div key={taskKey} className="card-elevated" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
                    <strong>{formatMetricLabel(taskKey)}</strong>
                    <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                      <StatusBadge
                        variant={summary.pass_rate >= 0.8 ? "ok" : summary.pass_rate >= 0.6 ? "warn" : "err"}
                        label={`Pass ${(summary.pass_rate * 100).toFixed(1)}% (${summary.passed_cases}/${summary.total_cases})`}
                      />
                      <StatusBadge
                        variant="neutral"
                        label={`P50 ${summary.latency.p50_ms?.toFixed(0) ?? "N/A"} ms · P95 ${summary.latency.p95_ms?.toFixed(0) ?? "N/A"} ms`}
                      />
                      <StatusBadge
                        variant="neutral"
                        label={`Cost: ${formatNullableCost(summary.token_usage.estimated_cost_usd)}`}
                      />
                    </div>
                  </div>

                  {/* Responsive Metric Bars */}
                  <div className="grid-2">
                    {Object.entries(summary.metrics).map(([metricKey, value]) => {
                      const pct = value !== null ? Math.min(100, Math.max(0, value * 100)) : 0;
                      const barClass = pct >= 85 ? "ok" : pct >= 60 ? "" : "warn";
                      return (
                        <div key={metricKey} className="bar-row">
                          <div className="bar-row-head">
                            <span>{formatMetricLabel(metricKey)}</span>
                            <span className="mono">
                              {value !== null ? `${pct.toFixed(1)}%` : "N/A"}
                            </span>
                          </div>
                          <div className="bar-track">
                            <div className={`bar-fill ${barClass}`} style={{ width: `${pct}%` }} />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}

              {/* Failed Cases & Error Inspector */}
              <div>
                <h3 className="card-title" style={{ marginBottom: "0.55rem" }}>
                  Non-Passing / Failed Cases in Selected Run ({failedCases.length})
                </h3>
                {failedCases.length === 0 ? (
                  <div className="alert alert-ok">All cases in this run passed!</div>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Case ID</th>
                          <th>Task</th>
                          <th>Status</th>
                          <th>Latency</th>
                          <th>Error / Score Breakdown</th>
                        </tr>
                      </thead>
                      <tbody>
                        {failedCases.map(({ task, caseResult }) => (
                          <tr key={`${task}-${caseResult.case_id}`}>
                            <td className="mono">{caseResult.case_id}</td>
                            <td>{task}</td>
                            <td>
                              <StatusBadge
                                variant={caseResult.success ? "warn" : "err"}
                                label={caseResult.success ? "Metric Failed" : "Execution Error"}
                              />
                            </td>
                            <td>{caseResult.latency_ms?.toFixed(0) ?? "N/A"} ms</td>
                            <td style={{ fontSize: "0.8rem" }}>
                              {caseResult.error ? (
                                <span style={{ color: "var(--status-err)" }}>{caseResult.error}</span>
                              ) : (
                                <span className="mono" style={{ color: "var(--text-muted)" }}>
                                  {JSON.stringify(caseResult.scores)}
                                </span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </section>
          )}
        </>
      )}
    </>
  );
}
