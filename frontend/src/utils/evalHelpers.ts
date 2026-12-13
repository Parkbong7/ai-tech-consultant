import type { EvalCaseResult, EvalRunReport } from "../types/api.ts";

export interface CombinedScopeSummary {
  runsCount: number;
  totalCases: number;
  executedCases: number;
  passedCases: number;
  passRate: number;
  estimateValidityAvg: number | null;
  humanApprovalAvg: number | null;
  runIds: string[];
}

export function partitionEvalRuns(runs: EvalRunReport[]): {
  liveRuns: EvalRunReport[];
  mockRuns: EvalRunReport[];
} {
  const liveRuns: EvalRunReport[] = [];
  const mockRuns: EvalRunReport[] = [];
  for (const run of runs) {
    if (run.execution_mode === "mock_offline") {
      mockRuns.push(run);
    } else {
      liveRuns.push(run);
    }
  }
  return { liveRuns, mockRuns };
}

export function combineScopeLiveRuns(
  liveRuns: EvalRunReport[],
  modelFilter?: string,
): CombinedScopeSummary | null {
  const scopeRuns = liveRuns.filter(
    (r) => Boolean(r.tasks.meeting_to_scope) && (!modelFilter || r.model === modelFilter),
  );
  if (scopeRuns.length === 0) return null;

  // Sum distinct cases by case_id (oldest-to-newest preserves subset combination deterministically).
  const seenCases = new Map<string, EvalCaseResult>();
  const runIds: string[] = [];

  for (const run of scopeRuns) {
    const cases = run.cases?.meeting_to_scope ?? [];
    let contributed = false;
    for (const entry of cases) {
      if (!seenCases.has(entry.case_id)) {
        seenCases.set(entry.case_id, entry);
        contributed = true;
      }
    }
    if (contributed) {
      runIds.push(run.run_id);
    }
  }

  const uniqueCases = [...seenCases.values()];
  if (uniqueCases.length === 0) return null;

  const executedCases = uniqueCases.filter((c) => c.success).length;
  const passedCases = uniqueCases.filter((c) => c.success && c.scores?.passed === true).length;

  const avgScore = (key: string): number | null => {
    const vals = uniqueCases
      .filter((c) => c.success && typeof c.scores?.[key] === "number")
      .map((c) => Number(c.scores[key]));
    if (vals.length === 0) return null;
    return vals.reduce((acc, v) => acc + v, 0) / vals.length;
  };

  return {
    runsCount: runIds.length,
    totalCases: uniqueCases.length,
    executedCases,
    passedCases,
    passRate: passedCases / uniqueCases.length,
    estimateValidityAvg: avgScore("estimate_validity"),
    humanApprovalAvg: avgScore("human_approval_enforcement"),
    runIds,
  };
}

export interface ModelBenchmarkSnapshot {
  model: string;
  runsCount: number;
  kbLatest?: EvalRunReport["tasks"]["knowledge_brain"];
  inboxLatest?: EvalRunReport["tasks"]["inbox_agent"];
  scopeCombined: CombinedScopeSummary | null;
  scopeLatencyP50Ms: number | null;
}

export function buildModelComparisonSnapshot(
  liveRuns: EvalRunReport[],
  model: string,
): ModelBenchmarkSnapshot {
  const modelRuns = liveRuns.filter((r) => r.model === model);
  const pickLatest = (taskKey: "knowledge_brain" | "inbox_agent" | "meeting_to_scope") => {
    const matching = modelRuns
      .filter((r) => Boolean(r.tasks[taskKey]))
      .sort((a, b) => b.generated_at.localeCompare(a.generated_at));
    return matching[0]?.tasks[taskKey];
  };

  const scopeCombined = combineScopeLiveRuns(modelRuns, model);
  const scopeRuns = modelRuns
    .filter((r) => Boolean(r.tasks.meeting_to_scope))
    .sort((a, b) => b.generated_at.localeCompare(a.generated_at));

  return {
    model,
    runsCount: modelRuns.length,
    kbLatest: pickLatest("knowledge_brain"),
    inboxLatest: pickLatest("inbox_agent"),
    scopeCombined,
    scopeLatencyP50Ms: scopeRuns[0]?.tasks.meeting_to_scope?.latency.p50_ms ?? null,
  };
}

export function extractFailedCases(run: EvalRunReport): Array<{
  task: string;
  caseResult: EvalCaseResult;
}> {
  const failed: Array<{ task: string; caseResult: EvalCaseResult }> = [];
  if (!run.cases) return failed;
  for (const [task, list] of Object.entries(run.cases)) {
    for (const item of list) {
      if (!item.success || item.scores?.passed !== true) {
        failed.push({ task, caseResult: item });
      }
    }
  }
  return failed;
}

export function formatMetricLabel(key: string): string {
  return key
    .replace(/_at_k/g, "@5")
    .split("_")
    .map((word) => (word ? word[0].toUpperCase() + word.slice(1) : ""))
    .join(" ");
}

export function formatNullableCost(cost: number | null | undefined): string {
  if (cost === null || cost === undefined) {
    return "Unavailable (not exposed)";
  }
  return `$${cost.toFixed(6)}`;
}
