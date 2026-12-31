import {
  operations, parseAcquisitionTaskListResponse, parseAuditLogResponse, parseChangeListResponse,
  parseCostResponse, parseDeletionJobListResponse, parseDenominatorResponse, parseGapListConsoleResponse,
  parseImpactResponse, parsePolicyState, parseQualityResponse, parseReleaseDetailResponse,
  parseReleaseListResponse, parseReviewQueueResponse, parseSourceListResponse,
} from "../../../../packages/schemas/codegen/generated/ts-api";
import raw from "./fixture.json";

export type FixtureRole = "reader" | "operator" | "policy_owner";

// Only a server-side test setting selects a simulation. No session or
// production identity is established. Browser input never selects the role.
export function fixtureRole(host: string | null): FixtureRole | null {
  const role = process.env.ONJEON_CONSOLE_FIXTURE_ROLE;
  return host && /^127\.0\.0\.1:\d+$/.test(host) &&
    process.env.ONJEON_CONSOLE_FIXTURE_FACTORS === "2" &&
    (role === "reader" || role === "operator" || role === "policy_owner") ? role : null;
}

function canAccess(role: FixtureRole, id: string, method: string) {
  return operations.some((o) => o.id === id && o.surface === "console" && !o.skeleton &&
    o.method === method && o.cache === "private_no_store" && o.roles.includes(role));
}

export function snapshot(role: FixtureRole) {
  for (const id of Object.keys(raw)) {
    if (!canAccess(role, id, "GET")) return null;
  }
  const data = {
    sources: parseSourceListResponse(raw.list_console_sources),
    denominator: parseDenominatorResponse(raw.get_console_denominator),
    changes: parseChangeListResponse(raw.list_console_changes),
    reviews: parseReviewQueueResponse(raw.list_console_review_queue),
    impact: parseImpactResponse(raw.list_console_impact),
    releases: parseReleaseListResponse(raw.list_console_releases),
    release: parseReleaseDetailResponse(raw.get_console_release),
    quality: parseQualityResponse(raw.list_console_quality),
    audit: parseAuditLogResponse(raw.list_console_audit_log),
    policy: parsePolicyState(raw.get_console_policy),
    gaps: parseGapListConsoleResponse(raw.list_console_gaps),
    acquisitions: parseAcquisitionTaskListResponse(raw.list_console_acquisition_tasks),
    deletions: parseDeletionJobListResponse(raw.list_console_deletion_jobs),
    cost: parseCostResponse(raw.get_console_cost),
  };
  const id = data.release.manifest.release_id;
  if (Object.values(data).some((item) => item.release_id !== id) || data.release.release.withdrawn ||
      data.release.release.release_id !== id || data.release.manifest.label_dictionary_version !== "test-only") return null;
  return {
    ...data,
    maySimulate: role === "policy_owner" && canAccess(role, "update_console_policy", "PUT"),
  };
}
