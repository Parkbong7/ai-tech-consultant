import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { apiRequest } from "../src/api/client.ts";
import type {
  EvalRunReport,
  FollowUpAnalysisResponse,
  GenerateProposalResponse,
  RequirementComparisonItem,
  ScopeChangeItem,
} from "../src/types/api.ts";
import {
  buildModelComparisonSnapshot,
  combineScopeLiveRuns,
  extractFailedCases,
  formatNullableCost,
  partitionEvalRuns,
} from "../src/utils/evalHelpers.ts";
import {
  countScopeCoverage,
  formatHourDelta,
  groupComparisonsByStatus,
} from "../src/utils/followUpHelpers.ts";

describe("Stage 3 Follow-up Analysis Helpers & API Contract", () => {
  it("groups requirement comparisons and scope coverage accurately", () => {
    const comparisons: RequirementComparisonItem[] = [
      {
        requirement_key: "REQ-001",
        change_status: "unchanged",
        original_requirement_id: "REQ-001",
        follow_up_requirement_id: "REQ-001",
        title: "301 Redirects",
        original_description: "Redirects",
        updated_description: "Redirects",
        priority: "must_have",
        reason: "No change",
        speaker_evidence: null,
      },
      {
        requirement_key: "FREQ-001",
        change_status: "newly_added",
        original_requirement_id: null,
        follow_up_requirement_id: "FREQ-001",
        title: "Native iOS App",
        original_description: null,
        updated_description: "Native iOS app",
        priority: "nice_to_have",
        reason: "Added in follow-up",
        speaker_evidence: null,
      },
    ];
    const grouped = groupComparisonsByStatus(comparisons);
    assert.equal(grouped.unchanged.length, 1);
    assert.equal(grouped.newly_added.length, 1);
    assert.equal(grouped.modified.length, 0);
    assert.equal(grouped.removed.length, 0);

    const changes: ScopeChangeItem[] = [
      {
        change_id: "CHG-001",
        requirement_key: "FREQ-001",
        original_requirement_id: null,
        title: "Native iOS App",
        change_status: "newly_added",
        coverage_status: "out_of_scope",
        already_covered_by_original_scope: false,
        requires_additional_configuration: false,
        requires_additional_custom_development: false,
        out_of_scope: true,
        rationale: "Excluded natively.",
        out_of_scope_evidence: "Proposal exclusions explicitly forbid native mobile apps.",
        affected_scope_ids: [],
      },
    ];
    const coverage = countScopeCoverage(changes);
    assert.equal(coverage.out_of_scope, 1);
    assert.equal(formatHourDelta(4, 6), "+4.0 to +6.0 hrs");
    assert.equal(formatHourDelta(-2, -4), "-2.0 to -4.0 hrs");
    assert.equal(formatHourDelta(0, 0), "0.0 hrs (No change)");
  });

  it("calls getProposal and analyzeFollowUp with exact matching IDs", async () => {
    const originalFetch = globalThis.fetch;
    const calledUrls: string[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      calledUrls.push(url);
      if (url.endsWith("/api/scope/proposals/PROP-EVAL-BASE-001")) {
        return new Response(
          JSON.stringify({
            meeting_id: "mtg-eval-baseline",
            proposal: { proposal_id: "PROP-EVAL-BASE-001" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          original_meeting_id: "mtg-eval-baseline",
          original_proposal_id: "PROP-EVAL-BASE-001",
          follow_up_meeting_id: "mtg-fu-1",
          follow_up_transcript: "No changes.",
          requirement_comparisons: [],
          scope_changes: [],
          product_research: [],
          updated_estimates: {
            items: [],
            original_total_min_hours: 14,
            original_total_max_hours: 22,
            revised_total_min_hours: 14,
            revised_total_max_hours: 22,
            delta_min_hours: 0,
            delta_max_hours: 0,
            revised_configuration_min_hours: 6,
            revised_configuration_max_hours: 10,
            revised_custom_development_min_hours: 8,
            revised_custom_development_max_hours: 12,
            hour_change_summary: "No change",
            validation_fallback: false,
            fallback_reason: null,
          },
          revised_proposal: {
            approval_status: "pending_human_approval",
            requires_human_approval: true,
            auto_send_enabled: false,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      const detail = await apiRequest<GenerateProposalResponse>(
        "http://localhost:8003/api/scope/proposals/PROP-EVAL-BASE-001",
      );
      assert.equal(detail.meeting_id, "mtg-eval-baseline");

      const fu = await apiRequest<FollowUpAnalysisResponse>(
        "http://localhost:8003/api/scope/analyze-follow-up",
        {
          method: "POST",
          body: {
            original_proposal_id: "PROP-EVAL-BASE-001",
            original_meeting_id: "mtg-eval-baseline",
            follow_up_meeting_id: "mtg-fu-1",
            follow_up_transcript: "No changes.",
          },
        },
      );
      assert.equal(fu.revised_proposal.approval_status, "pending_human_approval");
      assert.equal(calledUrls.length, 2);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});

describe("Stage 3 Evaluation Dashboard Helpers", () => {
  it("separates live vs mock runs, combines distinct scope cases, and preserves null costs", () => {
    const runs: EvalRunReport[] = [
      {
        run_id: "scope-run-1",
        generated_at: "2026-12-12T12:08:31Z",
        execution_mode: "live_http",
        provider: "gemini",
        model: "gemini-3.5-flash-lite",
        task_filter: "scope",
        claude_access_available: false,
        tasks: {
          meeting_to_scope: {
            total_cases: 1,
            executed_successfully: 1,
            failed_cases: 0,
            passed_cases: 1,
            pass_rate: 1.0,
            metrics: { estimate_validity: 1.0, human_approval_enforcement: 1.0 },
            latency: { count: 1, min_ms: 1000, mean_ms: 1000, p50_ms: 1000, p95_ms: 1000, max_ms: 1000 },
            token_usage: { prompt_tokens: null, completion_tokens: null, total_tokens: null, estimated_cost_usd: null },
          },
        },
        cases: {
          meeting_to_scope: [
            {
              case_id: "scope-eval-001",
              success: true,
              error: null,
              provider: "gemini",
              model: "gemini-3.5-flash-lite",
              latency_ms: 1000,
              scores: { estimate_validity: 1.0, human_approval_enforcement: 1.0, passed: true },
            },
          ],
        },
      },
      {
        run_id: "scope-run-2",
        generated_at: "2026-12-12T13:14:14Z",
        execution_mode: "live_http",
        provider: "gemini",
        model: "gemini-3.5-flash-lite",
        task_filter: "scope",
        claude_access_available: false,
        tasks: {
          meeting_to_scope: {
            total_cases: 1,
            executed_successfully: 1,
            failed_cases: 0,
            passed_cases: 0,
            pass_rate: 0.0,
            metrics: { estimate_validity: 1.0, human_approval_enforcement: 1.0 },
            latency: { count: 1, min_ms: 2000, mean_ms: 2000, p50_ms: 2000, p95_ms: 2000, max_ms: 2000 },
            token_usage: { prompt_tokens: null, completion_tokens: null, total_tokens: null, estimated_cost_usd: null },
          },
        },
        cases: {
          meeting_to_scope: [
            {
              case_id: "scope-eval-002",
              success: true,
              error: null,
              provider: "gemini",
              model: "gemini-3.5-flash-lite",
              latency_ms: 2000,
              scores: { estimate_validity: 1.0, human_approval_enforcement: 1.0, passed: false },
            },
          ],
        },
      },
      {
        run_id: "mock-run",
        generated_at: "2026-12-12T10:00:00Z",
        execution_mode: "mock_offline",
        provider: "mock",
        model: "mock-offline",
        task_filter: "all",
        claude_access_available: false,
        tasks: {},
      },
    ];

    const { liveRuns, mockRuns } = partitionEvalRuns(runs);
    assert.equal(liveRuns.length, 2);
    assert.equal(mockRuns.length, 1);

    const combined = combineScopeLiveRuns(liveRuns, "gemini-3.5-flash-lite");
    assert.ok(combined);
    assert.equal(combined.totalCases, 2);
    assert.equal(combined.passedCases, 1);
    assert.equal(combined.passRate, 0.5);
    assert.equal(combined.humanApprovalAvg, 1.0);

    const primarySnap = buildModelComparisonSnapshot(liveRuns, "gemini-3.5-flash-lite");
    assert.equal(primarySnap.runsCount, 2);
    assert.equal(primarySnap.scopeCombined?.totalCases, 2);
    const otherSnap = buildModelComparisonSnapshot(liveRuns, "gemini-3.1-flash-lite");
    assert.equal(otherSnap.runsCount, 0);
    assert.equal(otherSnap.scopeCombined, null);

    const failed = extractFailedCases(runs[1]);
    assert.equal(failed.length, 1);
    assert.equal(failed[0].caseResult.case_id, "scope-eval-002");

    assert.equal(formatNullableCost(null), "Unavailable (not exposed)");
    assert.equal(formatNullableCost(0.0125), "$0.012500");
  });

  it("submits and retrieves proposal review decisions without auto-sending", async () => {
    const originalFetch = globalThis.fetch;
    const requests: Array<{ url: string; method?: string; body?: string }> = [];
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      requests.push({
        url,
        method: init?.method,
        body: typeof init?.body === "string" ? init.body : undefined,
      });
      if (init?.method === "POST") {
        return new Response(
          JSON.stringify({
            decision_id: "DEC-1001",
            proposal_id: "PROP-REV-100",
            approval_status: "approved",
            reviewer: "Lead Consultant",
            reviewer_notes: "Looks accurate.",
            decided_at: "2026-12-12T22:00:00Z",
            auto_send_enabled: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify([
          {
            decision_id: "DEC-1001",
            proposal_id: "PROP-REV-100",
            approval_status: "approved",
            reviewer: "Lead Consultant",
            reviewer_notes: "Looks accurate.",
            decided_at: "2026-12-12T22:00:00Z",
            auto_send_enabled: false,
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      const saved = await apiRequest<{ approval_status: string; auto_send_enabled: boolean }>(
        "http://localhost:8003/api/scope/proposals/PROP-REV-100/decision",
        {
          method: "POST",
          body: {
            decision: "approved",
            reviewer: "Lead Consultant",
            reviewer_notes: "Looks accurate.",
          },
        },
      );
      assert.equal(saved.approval_status, "approved");
      assert.equal(saved.auto_send_enabled, false);

      const history = await apiRequest<Array<{ decision_id: string }>>(
        "http://localhost:8003/api/scope/proposals/PROP-REV-100/decisions",
      );
      assert.equal(history.length, 1);
      assert.equal(history[0].decision_id, "DEC-1001");
      assert.equal(requests.length, 2);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
