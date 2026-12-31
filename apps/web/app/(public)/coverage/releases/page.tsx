import { CorrectionReasonMetadata } from "../../../../../../packages/schemas/codegen/generated/ts";
import { currentRelease } from "@/lib/status";
import { history } from "@/lib/history";

export const metadata = { title: "변경과 정정" };
export const dynamic = "force-dynamic";

export default async function Releases() {
  const current = await currentRelease();
  const entries = current ? history(current) : [];
  const corrected = entries.filter((row) => row.reason);
  return (
    <article>
      <p className="kicker">시험 자료</p>
      <h1>변경과 정정</h1>
      <h2>자료 판 이력</h2>
      {!entries.length ? <p role="status">현재 판을 확인하지 못했어요.</p> :
        <ol>{entries.map(({ release }, i) => (
          <li key={release.release_id}>
            <strong>{release.release_id}{i === 0 && " · 현재 판"}</strong>
            <p>생성일 <time dateTime={release.created_at}>{new Date(release.created_at).toISOString().slice(0, 10)}</time> (UTC)</p>
            <p>조사 대상 목록 판 {release.coverage_summary.denominator_version}</p>
          </li>
        ))}</ol>}
      <h2>정정 이력</h2>
      {corrected.length ? <dl>{corrected.map(({ reason, release }) => (
        <div key={release.release_id}><dt>{release.release_id}</dt><dd>{CorrectionReasonMetadata[reason!].screenKo}</dd></div>
      ))}</dl> : <p>공개된 정정 기록을 확인할 수 없습니다.</p>}
      <a href="/coverage">자료 범위로 돌아가기</a>
    </article>
  );
}
