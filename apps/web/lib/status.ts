import type { CoverageLayerRate } from "../../../packages/schemas/codegen/generated/ts-api";
import { api } from "./api";

export const labels = new Map([
  ["listing", "상품 목록"], ["source_document", "보존 원문"], ["clause", "약관 조항"],
  ["reference", "연결 근거"], ["price", "가격 자료"],
  ["last_attempt", "마지막 수집 시도"], ["last_success", "마지막 수집 성공"],
  ["content_checked", "내용 확인"], ["released", "자료 배포"],
]);

export function validId(value: string) {
  return /^[A-Za-z0-9][A-Za-z0-9:/._@-]{0,127}$/.test(value);
}

function validCount(value: number) {
  return Number.isSafeInteger(value) && value >= 0;
}

function validLayers(rows: CoverageLayerRate[]) {
  return rows.length > 0 && new Set(rows.map((row) => row.layer)).size === rows.length &&
    rows.every(({ layer, acquired_count: got, denominator_count: total }) =>
      validId(layer) && validCount(got) && validCount(total) && got <= total);
}

export async function currentRelease() {
  const current = await api.current();
  if (!current || !validId(current.release_id) || !Number.isFinite(Date.parse(current.created_at)) ||
      !validId(current.coverage_summary.denominator_version) || !validLayers(current.coverage_summary.layers)) return null;
  return current;
}

export async function coverageStatus() {
  const [status, current, gaps] = await Promise.all([api.status(), currentRelease(), api.gaps()]);
  if (!status || !validId(status.release_id) || !validId(status.denominator_version) ||
      !validLayers(status.layers) ||
      status.unacquired_reasons.some((r) => !validCount(r.count) || r.acquisition_status === "archived") ||
      status.freshness.some((r) => !validCount(r.count) || !validId(r.measure))) return null;

  // Never mix snapshots. A stand-alone status response still has its own release ID.
  if (current && (status.release_id !== current.release_id ||
      status.denominator_version !== current.coverage_summary.denominator_version)) return null;
  return {
    status,
    gaps: gaps?.release_id === status.release_id && gaps.items.every((item) => validId(item.gap_id))
      ? gaps.items : null,
  };
}
