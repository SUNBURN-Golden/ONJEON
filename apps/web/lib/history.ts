import { parseCurrentReleaseResponse, type CurrentReleaseResponse } from "../../../packages/schemas/codegen/generated/ts-api";
import { parseCorrectionReason, type CorrectionReason } from "../../../packages/schemas/codegen/generated/ts";
import { validId } from "./status";

type Entry = { release: CurrentReleaseResponse; reason?: CorrectionReason };

// The public API exposes only the head. A local test operator may supply prior
// public response snapshots, newest first, and a correction reason per release.
// Never infer a correction from a changed denominator, nor read console records.
export function history(current: CurrentReleaseResponse): Entry[] {
  const head = [{ release: current }];
  try {
    const snapshots: unknown = JSON.parse(process.env.ONJEON_TEST_HISTORY ?? "[]");
    if (!Array.isArray(snapshots) || !snapshots.length) return head;
    const seen = new Set<string>();
    let time = Infinity;
    const entries: Entry[] = [];
    for (const row of snapshots) {
      const release = parseCurrentReleaseResponse(row.release);
      const date = Date.parse(release.created_at);
      if (!validId(release.release_id) || !validId(release.coverage_summary.denominator_version) ||
          seen.has(release.release_id) || !Number.isFinite(date) || date >= time) return head;
      seen.add(release.release_id);
      time = date;
      entries.push({
        release,
        reason: row.reason == null ? undefined : parseCorrectionReason(row.reason),
      });
    }
    return JSON.stringify(entries[0].release) === JSON.stringify(current) ? entries : head;
  } catch {
    return head;
  }
}
