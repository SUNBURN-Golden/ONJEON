# Audit 9 계획 공백 — 과거 판본·두 경로 분모 조사·일일 확인 달성률

노드 `audit9-plan-history-and-denominator-gaps` · 2026-12-08 · 정적 계획·수락 기준 검증 기록

이 기록은 **계획·수락 기준**을 검증한다. 실제 공시 수집, 과거 판본 열거, 두 경로 AI 조사, 일일 달성률 측정, `/coverage` 응답을 실행한 증거가 아니다. O19 국내 IP 환경 전에는 픽스처·확보한 공시 진입점(8곳)으로 경로·시험만 한다.

## 1. 지적과 수정

| 지적 | 수정 |
|---|---|
| 어떤 과제도 과거·판매 중지 판본을 다루지 않음(P01, BLUEPRINT §7.1) | `T-DT-04`에 판매 중·판매 중지·과거 판본·개정 이력 열거와 `history-editions-enumerated` 추가. 한 목록의 존재/부재는 판매 상태 증거가 아니며 불일치는 `conflicting` |
| ADR-0006 §6의 두 경로 조사·대조 에이전트가 없음 | `T-DT-07` 신설. 서로 다른 두 경로(감독기관·협회, 보험사 공시실)의 `DiscoveryManifest` 보존, 대조 에이전트, 일치·신규 발견 0건·포획 추정으로 완전성·"전수" 판정 금지. `real_data` O19 |
| I17의 "전수"가 자기 참조 분모만 가짐 | `T-AP-04`가 `denominator_basis`의 독립 경로와 자기 참조 분모 금지를 요구. `coverage-denominator-basis-independent`와 I17 린트 유지 |
| M3의 "일일 확인 달성률" 부재 | `T-DT-05`·`daily-ops`에 성공 확인 소스 수 / 확인 대상 등록 소스 수 정의, 실패·미시도·차단 분리, `daily-check-achievement-rate` |
| 09 P01이 위 항목을 완료 증거로 연결하지 않음 | P01에 T-DT-07과 판매 중지·두 경로·일일 달성률·새 시험 ID 연결 |

계약 정본은 [tasks.json](../../../docs/blueprint/proposals/설계검토_결과/tasks.json), [03_작업명세](../../../docs/blueprint/proposals/설계검토_결과/03_작업명세.md), [09 P01](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md), [02 구현계약](../../../docs/blueprint/proposals/설계검토_결과/02_구현계약.md), [SYSTEM_CONTRACT §6](../../../docs/blueprint/SYSTEM_CONTRACT.md), [BLUEPRINT §7.1·I17·M3](../../../docs/BLUEPRINT.md)이다.

## 2. 검사기

[`tools/ci/check_history_denominator.py`](../../ci/check_history_denominator.py)는 작업 계약과 09·02·SYSTEM_CONTRACT만 읽고 다섯 규칙을 검사한다.

| 규칙 | 검사 |
|---|---|
| `HISTORY-EDITIONS` | T-DT-04의 판매 중지·과거 판본·개정 이력 열거, 판매 상태 증거 구분, 필수 시험 등록 |
| `AI-DENOM-SURVEY` | T-DT-07의 두 경로 조사·대조 에이전트, 경로별 `DiscoveryManifest`, 완전성·"전수" 금지, T-DT-04·T-KN-03 선행 |
| `DENOM-BASIS` | T-AP-04의 독립 경로 분모 근거, 자기 참조 분모 금지, I17 린트, 02 계약 응답 |
| `DAILY-RATE` | T-DT-05·`daily-ops`·SYSTEM_CONTRACT §6.2의 일일 확인 달성률 정의와 분리 공개 |
| `PURPOSE-P01` | 09 P01의 T-DT-04·T-DT-07·T-AP-04 연결과 완료 증거 문구 |

`--selftest`는 13개 변이를 각각 의도한 규칙으로 실패시킨다. CI `design-specs`가 selftest와 본 검사를 실행한다. 회귀 시험은 [`tools/tests/test_audit9_history_denominator.py`](../../tests/test_audit9_history_denominator.py)다.

## 3. 실행 결과

전체 출력과 재실행 명령은 [`verification.log`](verification.log)에 있다.

| 실행 | 결과 |
|---|---|
| `python3 -I tools/ci/check_history_denominator.py --selftest` | 13개 변이 모두 의도한 규칙으로 실패, 정상 1개 통과 |
| `python3 -I tools/ci/check_history_denominator.py` | 종료 0 |
| `python3 -I tools/ci/check_bootstrap.py --strict-paths` | 종료 0 |
| `python3 -I tools/ci/check_product_purpose.py` | 종료 0 |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 기계 47/47 · 존재 72/72 |
| `python3 tools/decision_status.py` | 결정 색인·표 동기화 |
| `python3 -m unittest discover -s tools/tests` | 1,941개 중 1,935개 통과, 6개 건너뜀 |
| `python3 -m unittest discover -s tools/ci/tests` | 26개 통과 |
| `cargo test --all --locked --offline` | 종료 0 |

## 4. 해석 제한

- 이 기록은 새 수락 시험이 **계획에 등록**됐음을 보인다. 각 시험이 실제 데이터·화면에서 통과했다는 뜻이 아니다.
- `T-DT-07`은 O19 전 실제 조사를 실행할 수 없다. 픽스처·확보한 공시 진입점으로 경로·대조 시험만 가능하다.
- I17·M3의 BLUEPRINT 상태는 여전히 미구현·관문 미통과다. `/coverage` 실제 응답과 일일 확인 달성률 실측은 별도 증거다.
- P01은 T-OP-08이 행의 구현 과제 전부와 실제 완료 증거를 확인할 때만 닫힌다. 이 기록은 P01을 닫지 않는다.

[결정](../../../docs/decisions/audit9-plan-history-and-denominator-gaps.md) · [감리 기록](../../../docs/blueprint/audits/2026-12-08_plan_history_denominator_gaps.md)
