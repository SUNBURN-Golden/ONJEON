import { AcquisitionStatusMetadata, FreshnessMetadata } from "../../../../../packages/schemas/codegen/generated/ts";
import { coverageStatus, labels } from "@/lib/status";

export const metadata = { title: "자료 범위" };
export const dynamic = "force-dynamic";

export default async function CoveragePage() {
  const data = await coverageStatus();
  return (
    <article>
      <p className="kicker">시험 자료 · 시장 통계로 사용할 수 없습니다</p>
      <h1>자료 범위</h1>
      <p className="lead">상품을 찾은 뒤 원문을 보관하고 조항과 근거를 연결합니다. 수집에 실패해도 조사 대상에는 남깁니다.</p>
      {!data ? (
        <p className="note" role="status">신뢰할 수 있는 집계를 불러오지 못했어요. <a href="/coverage">다시 확인하기</a></p>
      ) : (
        <>
          <p>자료 판 <strong>{data.status.release_id}</strong><br />조사 대상 목록 판 <strong>{data.status.denominator_version}</strong></p>
          <h2>단계별 확보율</h2>
          <p>각 단계의 확보 건수와 조사 대상 건수를 함께 표시합니다. 가격 자료 건수는 개인 견적을 의미하지 않습니다.</p>
          <dl aria-label="단계별 확보율">
            {data.status.layers.map(({ layer, acquired_count: count, denominator_count: total }) => (
              <div key={layer}>
                <dt>{labels.get(layer) ?? layer}</dt>
                <dd>{total > 0 ? <>확보 {count}건 / 대상 {total}건</> : "대상 없음 · 비율 미산출"}</dd>
              </div>
            ))}
          </dl>
          <h2>미확보 사유 분포</h2>
          {!data.status.unacquired_reasons.length ? <p>보고된 사유가 없습니다.</p> :
            <dl>{data.status.unacquired_reasons.map(({ acquisition_status: code, count }) => (
              <div key={code}><dt>{AcquisitionStatusMetadata[code].screenKo}</dt><dd>{count}건</dd></div>
            ))}</dl>}
          <h2>확인 시점별 최신성</h2>
          {!data.status.freshness.length ? <p>최신성 정보가 없습니다.</p> :
            <dl>{data.status.freshness.map(({ measure, freshness, count }) => (
              <div key={measure + freshness}>
                <dt>{labels.get(measure) ?? measure}</dt>
                <dd>{FreshnessMetadata[freshness].screenKo ?? "최근 확인"} · {count}건</dd>
              </div>
            ))}</dl>}
          <details>
            <summary>알려진 자료 공백</summary>
            {!data.gaps ? <p>같은 판의 공백 목록을 확인할 수 없습니다.</p> :
              !data.gaps.length ? <p>이 판에 등록된 공백이 없습니다.</p> :
              <dl>{data.gaps.map((gap) => (
                <div key={gap.gap_id}><dt>{gap.gap_id}</dt>
                  <dd>{gap.acquisition_status ? AcquisitionStatusMetadata[gap.acquisition_status].screenKo : "확인 중"}</dd>
                </div>
              ))}</dl>}
          </details>
        </>
      )}
      <a href="/coverage/releases">판별 변경과 정정 보기</a>
    </article>
  );
}
