import type {
  RequirementChangeStatus,
  RequirementComparisonItem,
  ScopeChangeCoverage,
  ScopeChangeItem,
} from "../types/api.ts";

export function groupComparisonsByStatus(
  comparisons: RequirementComparisonItem[],
): Record<RequirementChangeStatus, RequirementComparisonItem[]> {
  const grouped: Record<RequirementChangeStatus, RequirementComparisonItem[]> = {
    unchanged: [],
    modified: [],
    newly_added: [],
    removed: [],
  };
  for (const item of comparisons) {
    grouped[item.change_status].push(item);
  }
  return grouped;
}

export function countScopeCoverage(
  changes: ScopeChangeItem[],
): Record<ScopeChangeCoverage, number> {
  const counts: Record<ScopeChangeCoverage, number> = {
    already_covered: 0,
    additional_configuration: 0,
    additional_custom_development: 0,
    out_of_scope: 0,
  };
  for (const item of changes) {
    counts[item.coverage_status] += 1;
  }
  return counts;
}

export function formatHourDelta(deltaMin: number, deltaMax: number): string {
  if (deltaMin === 0 && deltaMax === 0) {
    return "0.0 hrs (No change)";
  }
  const fmt = (val: number) => (val >= 0 ? `+${val.toFixed(1)}` : val.toFixed(1));
  return `${fmt(deltaMin)} to ${fmt(deltaMax)} hrs`;
}
