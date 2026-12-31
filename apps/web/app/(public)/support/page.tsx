export const metadata = { title: "도움말" };
export default function Support() {
  return <article>
    <h1>도움말</h1>
    <p className="note">시험 환경에서는 문의와 요청을 접수하거나 발송하지 않습니다.</p>
    <h2>자료 문의</h2>
    <p>보고 있는 <a href="/coverage">자료의 범위</a>와 <a href="/status">수집 상태</a>를 먼저 확인하세요.</p>
    <h2>오류 신고</h2>
    <p>자료 판 번호와 약관의 조항 번호를 적어 두면 오류를 다시 찾을 수 있어요. 계약 번호와 건강 정보는 제외하세요.</p>
    <h2>삭제 요청</h2>
    <p>삭제 요청 창구는 아직 열리지 않았습니다. 신분증이나 계약서를 보내지 마세요.</p>
  </article>;
}
