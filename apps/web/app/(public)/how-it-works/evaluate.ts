"use server";

import { api } from "@/lib/api";
import { current, example, id } from "@/lib/example";

export async function evaluate(release: string, ref: string, form: FormData) {
  const unknown = "조건이나 원문을 확인하지 못했어요. 새로고침 후 다시 시도해 주세요.";
  const selection = form.get("excluded");
  if (selection !== "yes" && selection !== "no") return unknown;
  const basis = await example();
  if (!basis || release !== basis.release || ref !== basis.ref) return unknown;
  const result = await api.scenario({
    cov_id: id,
    facts: { accident: true, excluded: selection === "yes" },
    assumptions: {},
    idempotency_key: "web-" + crypto.randomUUID(),
  });
  if (!result || !current(result.result_state) || result.release_id !== basis.release ||
      result.cov_id !== id || result.blocked_by.length || result.remaining_gaps.length) return unknown;
  const e = result.evaluation;
  if (!e || e.release_id !== release || !e.evidence_refs.some((evidence) => evidence === basis.ref) ||
      e.missing_inputs.length) return unknown;
  if (e.payout.kind === "not_payable" && result.display_status === "not_applicable") {
    return "이 조건에서는 지급 대상에 해당하지 않습니다.";
  }
  const amounts = result.explain?.amounts;
  const a = amounts?.[0];
  if (result.display_status !== "confirmed" || e.payout.kind !== "payable" ||
      e.payout.amount?.kind !== "exact" || amounts?.length !== 1 || !a ||
      a.display_status !== "confirmed" || !a.source?.startsWith("scenario:") ||
      a.evidence_kind !== "terms" || a.applicability !== "applies" ||
      a.krw === undefined || !Number.isSafeInteger(a.krw) || a.krw !== e.payout.amount.krw) return unknown;
  return "이 조건에서 지급되는 예시 금액은 " + a.krw.toLocaleString("ko-KR") + "원입니다.";
}
