import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { HoldReasonMetadata, ReviewStatusMetadata } from "../../../../../packages/schemas/codegen/generated/ts";
import { fixtureRole, snapshot } from "../snapshot";
import { Drill } from "../drill";
import styles from "../console.module.css";

export const dynamic = "force-dynamic";
export const metadata = { title: "관제 연습" };
const screens = {
  denominator: "범위 지도",
  sources: "소스 상태",
  changes: "변경함",
  review: "검토함",
  impact: "영향 분석",
  releases: "배포함",
  quality: "품질",
  policy: "정책 설정",
  gaps: "공백과 확보 작업",
  audit: "감사 이력",
};

type Props = { params: Promise<{ screen?: string[] }> };

export default async function Console({ params }: Props) {
  const role = fixtureRole((await headers()).get("host"));
  const parts = (await params).screen ?? ["denominator"];
  if (!role || parts.length !== 1 || !Object.hasOwn(screens, parts[0])) notFound();
  const key = parts[0] as keyof typeof screens;
  const data = snapshot(role);
  if (!data) notFound();
  const s = data.release.manifest;

  return (
    <main className="shell">
      <p className="kicker">관제 연습 · 합성 S1 자료 · {role} · 두 단계 확인 모의 통과</p>
      <h1>{screens[key]}</h1>
      <p>시험 판 {s.release_id} · {s.created_at}</p>
      <nav className={styles.navigation} aria-label="관제 화면">
        {Object.entries(screens).map(([slug, name]) => (
          <a key={slug} aria-current={slug === key ? "page" : undefined} href={"/console/" + slug}>{name}</a>
        ))}
      </nav>
      {key === "denominator" && <>
        <h2>고정한 시험 원본</h2>
        <p>이 판에 포함된 원본만 집계합니다. 시장 조사 비율과 구분하세요.</p>
        <dl>{data.denominator.layers.map((l) => (
          <div key={l.layer}><dt>보존 자료</dt><dd>{l.acquired_count}건 / 대상 {l.denominator_count}건</dd></div>
        ))}</dl>
      </>}
      {key === "sources" && <dl>{data.sources.items.map((item) => (
        <div key={item.source_id}><dt>{item.source_id}</dt><dd>{item.last_observed_at} · 외부 연결 미확인</dd></div>
      ))}</dl>}
      {key === "changes" && <p>기록된 변경 {data.changes.items.length}건 · 이전 판과의 비교 자료가 없습니다.</p>}
      {key === "impact" && <p>등록된 영향 분석 {data.impact.items.length}건 · 계약 정보는 포함하지 않습니다.</p>}
      {key === "review" && <>
        <h2>AI 검증 감사</h2>
        <p>교차 확인과 반례 검사 결과를 같은 근거의 좌표 옆에 표시합니다. 보류 사례는 배포 판에서 제외됩니다.</p>
        {data.reviews.items.map((item) => {
          const r = item.source_region;
          return (
            <section key={item.assertion_id} className={styles.review}>
              <div>
                <h3>{ReviewStatusMetadata[item.review_status].screenKo}</h3>
                <p>{item.assertion_id}</p>
                {item.hold_reason && <strong>{HoldReasonMetadata[item.hold_reason].screenKo ?? item.hold_reason}</strong>}
                <p>코드 검사 {item.code_checks_passed ? "통과" : "미확인"} · 반례 {item.red_team_found_counterexample ? "발견" : "미발견"}</p>
                <dl>{item.verdicts.map((v) => (
                  <div key={v.agent_role}>
                    <dt>{v.agent_role === "approval" ? "교차 확인" : "반례 검사"}</dt>
                    <dd>{ReviewStatusMetadata[v.verdict].screenKo}</dd>
                  </div>
                ))}</dl>
              </div>
              <div className="note">
                <strong>근거 범위</strong>
                {r ? <>
                  <p>{r.page}쪽 · {r.x0}, {r.y0}, {r.x1}, {r.y1}</p>
                  <svg viewBox="0 0 440 70" aria-hidden="true">
                    <rect width="440" height="70" fill="#fffaf1" />
                    <rect x={r.x0} y={r.y0} width={r.x1-r.x0} height={r.y1-r.y0} fill="#e8d9cd" stroke="#9a371d" strokeWidth="2" />
                  </svg>
                </> : <p>문서 구획 단위 · 별도 좌표 없음</p>}
                {Array.from(new Set(item.verdicts.flatMap((v) => v.evidence_refs))).map((ref) => <p key={ref}>{ref}</p>)}
              </div>
            </section>
          );
        })}
      </>}
      {key === "releases" && <>
        <h2>고정한 판</h2>
        <p>{s.release_id} · {data.releases.items.length}건 · {data.release.release.withdrawn ? "철회" : "시험 배포"}</p>
        <p>내용 해시 {s.content_sha256}</p>
        <p>그림자 비교의 미해명 차이 {data.release.shadow_comparison_unexplained_diffs ?? "미집계"}</p>
      </>}
      {key === "quality" && <>
        <h2>판정과 호출</h2>
        <dl>{data.quality.items.map((row) => <div key={row.metric}><dt>승인된 주장</dt><dd>{row.numerator}건 / 검토 {row.denominator}건</dd></div>)}</dl>
        {data.cost.lines.map((row) => <p key={row.category}>모의 호출 {row.calls}건</p>)}
      </>}
      {key === "policy" && <>
        <h2>서킷 브레이커</h2>
        {data.maySimulate ? <Drill state={data.policy} /> :
          <p>읽기 전용 · 차단기 {data.policy.circuit_breaker_open ? "열림" : "닫힘"} · 실패 {data.policy.thresholds[0].value}회</p>}
      </>}
      {key === "gaps" && <>
        <h2>미확보 항목</h2>
        <p>등록된 공백 {data.gaps.items.length}건 · 확보 작업 {data.acquisitions.items.length}건</p>
        <p>이 판에는 문의 초안이 없습니다.</p>
      </>}
      {key === "audit" && <>
        <h2>정책 변경과 삭제 작업</h2>
        <p>정책 감사 기록 {data.audit.items.length}건</p>
        <p>삭제 작업 상태 묶음 {data.deletions.items.length}건</p>
      </>}
    </main>
  );
}
