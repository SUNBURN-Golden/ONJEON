import type { ResultState } from "../../../packages/schemas/codegen/generated/ts";
import { api } from "./api";
import { validId } from "./status";

export const id = "cov:ted:01BX5ZZKBKACTAV9WEVGEMMVRY/art7";

export function current(state: ResultState) {
  return state.input_freshness === "fresh" && state.knowledge_freshness === "fresh" &&
    state.usage_restriction === "none" && state.reproducible;
}

export async function example() {
  const detail = await api.detail(id);
  if (!detail || detail.cov_id !== id || !validId(detail.release_id) ||
      !current(detail.result_state) || detail.display_status !== "confirmed") return null;
  const [benefit, exclusions] = detail.layers;
  if (benefit?.layer !== "what_is_covered" || exclusions?.layer !== "when_not_paid") return null;
  const ref = benefit.lines[0]?.refs[0];
  const kinds = new Set(exclusions.lines.map((l) => l.kind));
  if (!ref?.startsWith("clause:") ||
      !["waiting", "exclusion", "reduction", "limit", "missing_inputs"].every((k) => kinds.has(k)) ||
      detail.layers.some((layer) => layer.lines.some((l) => l.dependency?.dependency_state === "held")) ||
      [...benefit.lines, ...exclusions.lines].some((l) =>
        !l.line.trim() || !l.refs.includes(ref) || l.display_status !== "confirmed" || l.gaps?.length)) return null;
  const evidence = await api.evidence(ref);
  if (!evidence || !evidence.quote_shown || !current(evidence.result_state) ||
      evidence.release_id !== detail.release_id || evidence.ref !== ref ||
      evidence.chain.map((item) => item.level).join("/") !== "clause/segment/edition/raw/source") return null;
  const [clause, segment, edition, raw, source] = evidence.chain;
  const hash = /^raw:sha256:([0-9a-f]{64})$/.exec(raw.ref)?.[1];
  const prefix = /^seg:([0-9a-f]{12,64}):/.exec(segment.ref)?.[1];
  if (!hash || !prefix || !hash.startsWith(prefix) || !source.ref.startsWith("obs:") ||
      !source.ref.endsWith("/" + hash.slice(0, 16)) || !id.startsWith("cov:" + edition.ref + "/") ||
      !ref.startsWith("clause:" + segment.ref + "/") || clause.ref !== ref || !clause.display.trim()) return null;
  return {
    release: detail.release_id,
    ref,
    quote: clause.display,
    conditions: exclusions.lines.map((line) => line.line),
  };
}
