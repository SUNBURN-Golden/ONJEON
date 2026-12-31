"use client";

import { useState } from "react";
import { evaluate } from "./evaluate";

export default function Choices({ release, reference }: { release: string; reference: string }) {
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState("");
  return (
    <form onSubmit={async (event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      setPending(true);
      try {
        setResult(await evaluate(release, reference, form));
      } catch {
        setResult("결과를 불러오지 못했어요. 다시 시도해 주세요.");
      } finally {
        setPending(false);
      }
    }}>
      <fieldset disabled={pending} onChange={() => setResult("")}>
        <legend>사고가 났을 때 제외 사유가 있었나요?</legend>
        <label><input type="radio" name="excluded" value="no" defaultChecked />제외 사유가 없었어요</label>
        <label><input type="radio" name="excluded" value="yes" />제외 사유가 있었어요</label>
      </fieldset>
      <button disabled={pending} type="submit">예시 결과 확인</button>
      <p role="status" className="result">{pending ? "조건을 확인 중입니다." : result}</p>
      {result && !pending && <a href="#clause">근거 조항 보기</a>}
    </form>
  );
}
