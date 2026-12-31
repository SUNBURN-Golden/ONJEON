"use client";

import { useState } from "react";
import { parsePolicyUpdateRequest, type PolicyState } from "../../../../packages/schemas/codegen/generated/ts-api";

export function Drill({ state }: { state: PolicyState }) {
  const [open, setOpen] = useState(state.circuit_breaker_open);
  const [threshold, setThreshold] = useState(state.thresholds[0].value);
  return (
    <form onSubmit={(event) => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      const value = Number(data.get("threshold"));
      if (!Number.isSafeInteger(value) || value < 1 || value > 10) return;
      const change = parsePolicyUpdateRequest({
        reason: "fixture_drill",
        thresholds: [{ name: "fixture_failures", value }],
        circuit_breaker_open: !open,
      });
      setThreshold(change.thresholds![0].value);
      setOpen(change.circuit_breaker_open!);
    }}>
      <p role="status">시험 차단기 {open ? "열림" : "닫힘"} · 실패 {threshold}회</p>
      <label>실패 기준 횟수
        <select name="threshold" defaultValue={threshold}>
          {Array.from({ length: 10 }, (_, i) => <option key={i}>{i + 1}</option>)}
        </select>
      </label>
      <button type="submit">{open ? "차단 해제 연습" : "차단 연습"}</button>
      <p>이 화면에서만 바뀌며 새로고침하면 초기화됩니다.</p>
    </form>
  );
}
