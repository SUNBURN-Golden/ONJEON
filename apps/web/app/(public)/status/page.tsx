import { coverageStatus } from "@/lib/status";

export const metadata = { title: "서비스 상태" };
export const dynamic = "force-dynamic";

export default async function Status() {
  const data = await coverageStatus();
  const problems = data?.status.unacquired_reasons.filter((row) =>
    ["failed", "blocked"].includes(row.acquisition_status) && row.count > 0);
  return (
    <article>
      <p className="kicker">시험 환경 · 이 페이지를 연 시점 기준</p>
      <h1>서비스 상태</h1>
      <h2>자료 범위 조회</h2>
      <p role="status">{data ? "집계에 연결되었습니다." : "집계 상태를 확인할 수 없습니다."}</p>
      <h2>공시 출처</h2>
      <p>{problems?.length ? "일부 출처에서 수집 실패 또는 접근 차단이 보고됐습니다." :
        "현재 출처별 장애 여부를 확인할 수 없습니다."}</p>
      <a href="/coverage">수집 상태와 미확보 사유 보기</a>
    </article>
  );
}
