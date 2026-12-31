import {
  operations,
  parseCoverageStatusResponse,
  parseCurrentReleaseResponse,
  parseGapListResponse,
  type ScenarioRequest,
} from "../../../packages/schemas/codegen/generated/ts-api";
import {
  parseCoverageDetail,
  parseEvidenceView,
  parsePublicScenarioResult,
} from "../../../packages/schemas/codegen/generated/ts";

// Only the enumerated operations below are reachable. The server never forwards
// browser headers, arbitrary paths, filter strings, or a caller-supplied origin.
async function read<T>(
  id: string,
  parse: (value: unknown) => T,
  params: Record<string, string> = {},
  request?: ScenarioRequest,
): Promise<T | null> {
  try {
    const url = new URL(process.env.ONJEON_API_URL ?? "");
    const operation = operations.find((o) => o.id === id);
    if (
      url.protocol !== "http:" || !["127.0.0.1", "[::1]"].includes(url.hostname) ||
      url.pathname !== "/" || url.username || url.password || url.hash || url.search ||
      !operation || operation.skeleton || operation.surface !== "public" ||
      operation.method !== (request ? "POST" : "GET")
    ) return null;

    url.pathname = operation.path.replace(/\{(\w+)\}/g, (_, key: string) => {
      if (!Object.hasOwn(params, key) || !params[key]) throw new Error("missing parameter");
      return encodeURIComponent(params[key]);
    });
    const response = await fetch(url, {
      method: operation.method,
      redirect: "error",
      cache: "no-store",
      credentials: "omit",
      signal: AbortSignal.timeout(4000),
      ...(request && {
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
      }),
    });
    if (!response.ok || !response.headers.get("content-type")?.startsWith("application/json")) return null;
    return parse(await response.json());
  } catch {
    // A missing release, stale contract or malformed value must not become a zero.
    return null;
  }
}

export const api = {
  current: () => read("get_current_release", parseCurrentReleaseResponse),
  status: () => read("get_coverage_status", parseCoverageStatusResponse),
  gaps: () => read("list_gaps", parseGapListResponse),
  detail: (cov_id: string) => read("get_coverage", parseCoverageDetail, { cov_id }),
  evidence: (ref: string) => read("get_evidence", parseEvidenceView, { ref }),
  scenario: (body: ScenarioRequest) =>
    read("create_scenario", parsePublicScenarioResult, {}, body),
};
