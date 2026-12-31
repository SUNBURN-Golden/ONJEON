import { example } from "@/lib/example";
import Choices from "./choices";

export const metadata = { title: "이용 방법" };
export const dynamic = "force-dynamic";

export default async function HowItWorks() {
  const data = await example();
  return (
    <article>
      <p className="kicker">이용 방법</p>
      <h1>선택부터 근거까지</h1>
      <p className="lead">상황을 고르고, 지급 여부를 바꾸는 이유를 읽고, 약관 원문에서 근거를 대조하세요. 확인되지 않은 내용은 판단을 보류합니다.</p>
      <h2>사고로 정액을 받는 사례</h2>
      <p className="note">합성 약관으로 만든 예시입니다. 실제 보험금이나 견적에 적용할 수 없습니다.</p>
      {!data ? <p role="status">사례와 원문을 함께 확인할 수 없습니다. <a href="/status">서비스 상태 보기</a></p> : (
        <>
          <h3>지급 여부를 바꾸는 조건</h3>
          <ul>{data.conditions.map((text) => <li key={text}>{text}</li>)}</ul>
          <Choices release={data.release} reference={data.ref} />
          <h2 id="clause" tabIndex={-1}>근거 조항</h2>
          <blockquote>{data.quote}</blockquote>
          <p>자료 판 {data.release}</p>
        </>
      )}
    </article>
  );
}
