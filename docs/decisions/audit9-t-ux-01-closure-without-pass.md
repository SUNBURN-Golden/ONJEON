# Audit 9 결정 — T-UX-01 완료는 확인 회차 통과 결과를 요구한다

Decided by Claude (ONJEON autoloop, 2026-12-08); reversible.

**Decision:** T-UX-01의 완료를 "수락 수치를 시험 전에 기록했다"에서 "DEC-D-16 확인 회차를 통과했다"로 바꾼다. (1) `T-UX-01`의 `done_criteria`·`tests`·`required_test_ids`는 첫 세션 전 커밋된 PREREG의 소유자 확인, 1회차(8~12명)의 문제 발견 전용, 새 비전문가 참가자 12명 이상의 가상 계약 확인 회차, 과제별 U1·U2·U3·U5 80% 이상·U4·U6·U7 90% 이상, 모든 과제 동일 오해 3명 이상 없음, 실패 과제의 새 참가자 재시험, k/n 보고를 요구한다. 수치 기록만 있거나 PREREG만 있거나 1회차 결과만 있는 상태는 완료가 아니며 09 P18·P19를 닫지 않는다. (2) `tools/ci/ux_result.py`가 확인 회차 결과 레코드의 PREREG 해시·소유자 확인·고정 시각·참가자 조건·과제별 수치·U7 설명·원문 대조를 검증하고, `tools/ci/check_ux_test_result.py`가 같은 계약을 `--contract`로, 실제 결과를 `--result`로 검사한다. (3) 출시 준비 판정기 `tools/release_readiness/check.py`는 P18·P19 행에 `ux_confirmation` 결과 레코드를 요구하고, 레코드가 없거나 해시가 다르거나 DEC-D-16 수치를 충족하지 못하면 두 행을 연다. (4) `T-OP-08`의 완료 기준과 `purpose-rows-all-closed` 시험은 P18·P19를 `ux_confirmation` 통과에 묶는다. (5) `T-OP-06`의 보안 점검 완료 기준은 미해결로 기록한 점검 항목을 다른 목적 행의 완료 근거로 쓰지 못하게 한다.

**Why:** Audit 9 finding은 T-UX-01이 수락 수치를 시험 전에 기록하기만 요구하고 충족 여부는 요구하지 않았으며, DEC-D-16 §2~§4의 PREREG와 12명 이상 확인 회차가 작업 계약·목적표에 이어지지 않았다고 지적했다. 그 상태에서는 T-UX-01을 병합하는 것만으로 09 P18·P19가 실제 시험 결과와 무관하게 닫힐 수 있었다. T-OP-06의 "미해결은 미해결로 적혀 있다" 같은 기록 중심 완료 기준도 같은 문제를 보여 준다. DEC-D-16은 이미 80%/90% 수치, 3명 반복 오해 실패, 12명 확인 회차, PREREG 동결을 정했지만 이를 기계적으로 확인하는 판정기가 없었다. 결과 레코드와 판정기 게이트를 추가하면 "기록했다"와 "통과했다"를 구분할 수 있다. 이 결정은 계획·판정 계약만 바꾸며 실제 사용자 시험을 실행하거나 P18·P19 완료 증거를 만들지 않는다.

**Options:** ['수치 기록 요구를 유지하고 T-UX-01의 완료 기준에 확인 회차 통과 문구만 추가한다. 기각: 판정기가 결과를 읽지 않으므로 문구만으로는 닫힘을 막지 못한다.', 'P18·P19를 T-OP-06의 미해결 기록 방식으로 닫는다. 기각: 미해결을 적은 것이 통과 증거가 될 수 없다.', '결과 레코드 형식·검증기·판정기 게이트를 추가해 확인 회차 수치가 충족될 때만 과제와 두 행을 닫는다. 채택.']

**적용 및 검증.** `tasks.json`의 T-UX-01·T-OP-06·T-OP-08, [03_작업명세](../../docs/blueprint/proposals/설계검토_결과/03_작업명세.md), [09 P18·P19](../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md), [BLUEPRINT §9.5](../BLUEPRINT.md#95-제품-완료와-개별-작업-완료-adr-0019adr-0022), [CI 검사기 안내](../../tools/ci/README.md), [출시 준비 판정기 안내](../../tools/release_readiness/README.md)를 갱신했다. [결과 검증기](../../tools/ci/ux_result.py)는 DEC-D-16 수치를 코드 상수로 고정하고, [계약 검사기](../../tools/ci/check_ux_test_result.py)는 T-UX-01이 그 요구를 계속 담고 있는지와 판정기가 `ux_confirmation`을 읽는지 확인한다. CI `design-specs`는 `--selftest`와 `--contract`를 실행한다. [회귀 시험](../../tools/tests/test_audit9_ux_test_closure.py)과 [판정기 시험](../../tools/tests/test_release_readiness.py)은 결과 누락·해시 불일치·U7 미달·3명 반복 오해·11명 표본·1회차 포함·소유자 확인 누락이 P18·P19를 열어 두는지 확인한다. 실행 기록은 [Audit 9 증거](../../tools/evidence/audit9-t-ux-01-closure-without-pass/README.md)에 남겼다.

실제 확인 회차는 실행되지 않았고 T-UX-01은 여전히 미완료다. 이 결정은 계획과 판정 계약을 강화할 뿐 참가자·시험 결과·P18·P19 완료 증거를 대신하지 않는다. PREREG 파일은 T-UX-01의 `docs/ux-tests/**` 권한에 속하며 이 감리 노드는 만들지 않는다.

**Revisit if:** 소유자가 DEC-D-16의 80%/90%·3명·12명 수치를 변경하거나 폐기할 때, P18·P19의 완료 증거가 바뀔 때, 또는 확인 회차 결과 형식이 실제 시험 기관의 산출물과 맞지 않아 새 형식이 필요할 때.
