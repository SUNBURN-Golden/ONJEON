# Audit 9 09 행 완료 증거 — 과제·시험·어휘 연결

노드 `audit9-09-row-task-mismatch` · 2026-12-08 · 정적 계획·수락 기준 검증 기록

이 기록은 **계획·수락 기준**을 검증한다. 실제 Q10 E2E, 모바일 릴리스·정정 표시, S1 (b) 실제 데이터 관문, 필요성 판단 실제 흐름, 가입내역 다섯 상태 화면을 실행한 증거가 아니다. 등록부가 비어 있으므로 판정기는 계속 P01~P20 open을 보고한다.

## 1. 지적과 수정

| 지적 | 수정 |
|---|---|
| P01이 Q10 E2E를 완료 증거로 두면서 입력 단계 과제 `T-TW-01`을 빼고 있었다 | P01 구현 작업에 `T-TW-01` 추가. `T-TW-01` 완료 기준의 Q10 명시와의 연결을 검사 |
| P02가 인용한 `acquisition-reason-not-counted`(T-DT-04)·`coverage-status-counts-acquired-only`(T-AP-04)의 소유 과제가 행에 있는지 정적 검사가 없었다 | 행 증거의 인용 시험과 주석 소유 과제를 `T-DT-04`·`T-AP-04` 등록과 대조. `check_product_purpose`의 P02 필수 소유 과제 유지 |
| P03이 담보 상세의 릴리스·정정 표시를 화면 열에 두면서 모바일 상세 과제 `T-MB-02`를 빼고 있었다 | P03 구현 작업에 `T-MB-02` 추가. `T-WB-01`(공개 웹 릴리스 이력)과 함께 검사 |
| P14가 S1 (b) 실제 데이터 관문 증거를 `T-OP-02` 없이 주장했다 | P14 구현 작업과 완료 증거에 `T-OP-02` 추가 |
| P17이 네 결과를 `keep`·`no_add`·`hold`·`review_add`로 적으면서 시험은 `unknown`을 네 번째 결과처럼 썼다 | 시험 ID를 `need-flow-keep-addnone-hold-reviewadd`로 바꾸고 네 `need_verdict` 값을 모두 검사. `unknown`은 이유의 `statement_kind`로만 남김 |
| P10과 `home` 기능이 "가입내역 상태 네 가지"라 했지만 어휘 정본은 다섯 값이다 | 09·`tasks.json`·판정기·README·회귀 시험을 `policy_holdings_status`의 다섯 값으로 맞추고, 판정기가 어휘 JSON에서 상태를 읽게 함 |

계약 정본은 [tasks.json](../../../docs/blueprint/proposals/설계검토_결과/tasks.json), [09](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md), [03_작업명세](../../../docs/blueprint/proposals/설계검토_결과/03_작업명세.md), [판정기](../../release_readiness/check.py), [어휘 정본](../../../packages/schemas/vocabulary.json)이다.

## 2. 검사기

[`tools/ci/check_row_task_links.py`](../../ci/check_row_task_links.py)는 09·`tasks.json`·`vocabulary.json`·판정기만 읽고 다섯 규칙을 검사한다.

| 규칙 | 검사 |
|---|---|
| `ROW-EVIDENCE-TASK` | 행 완료 증거가 이름으로 인용한 모든 `T-xx-nn`이 그 행의 구현 작업 목록에 있음 |
| `ROW-EVIDENCE-TEST` | 행이 인용한 등록 시험 ID를 그 행의 과제가 구현함. `` `시험`(T-xx-nn) `` 표기의 소유 과제가 그 시험을 등록함 |
| `ROW-Q10` | P01의 Q10 증거에 `T-TW-01`이 있고 `T-TW-01` 완료 기준이 Q10을 명시함 |
| `ROW-NEED-VERDICT` | T-AP-09의 need-flow 시험이 `need_verdict` 정본 값 넷을 모두 덮고, `unknown`을 결과로 쓰지 않음 |
| `ROW-HOLDINGS-STATES` | "가입내역 상태 N 가지"·`home_states_N`·판정기의 P10 상태가 `policy_holdings_status` 값 수와 같고, P10 증거가 모든 값을 명시함 |

`--selftest`는 8개 변이를 각각 의도한 규칙으로 실패시킨다. CI `design-specs`가 selftest와 본 검사를 실행한다. 회귀 시험은 [`tools/tests/test_audit9_row_task_links.py`](../../tests/test_audit9_row_task_links.py)이고, 판정기의 다섯 상태 계약은 [`tools/tests/test_release_readiness.py`](../../tests/test_release_readiness.py)가 어휘 정본과 대조한다.

## 3. 실행 결과

전체 출력과 재실행 명령은 [`verification.log`](verification.log)에 있다.

| 실행 | 결과 |
|---|---|
| `python3 -I tools/ci/check_row_task_links.py --selftest` | 8개 변이 모두 의도한 규칙으로 실패, 정상 1개 통과 |
| `python3 -I tools/ci/check_row_task_links.py` | 종료 0 |
| `python3 -I tools/ci/check_product_purpose.py --selftest` | 5개 변이 모두 의도한 규칙으로 실패, 정상 1개 통과 |
| `python3 -I tools/ci/check_product_purpose.py` | 종료 0 |
| `python3 -I tools/ci/check_bootstrap.py --strict-paths` | 종료 0 |
| `python3 -I tools/ci/check_history_denominator.py` | 종료 0 |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 기계 47/47 · 존재 72/72 |
| `python3 -I tools/blueprint_status.py` | 종료 0 |
| `python3 tools/decision_status.py` | 결정 색인·표 동기화 |
| `python3 -m unittest discover -s tools/tests` | 1,977개 중 1,971개 통과, 6개 건너뜀 |
| `python3 -m unittest discover -s tools/ci/tests` | 27개 통과 |
| `cargo test --all --locked --offline` | 종료 0 |
| `cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline` | 종료 0 |
| `cargo test --manifest-path packages/rules-engine/order-tests/Cargo.toml --locked --offline` | 종료 0 |

## 4. 해석 제한

- 이 기록은 행·과제·시험·어휘 연결과 정적 검사가 **계획에 등록**됐음을 보인다. 각 시험이 실제 데이터·화면에서 통과했다는 뜻이 아니다.
- `T-OP-02`는 D-02와 실제 R2 원본·이종 계열 검수·화면 S1 증거 없이는 통과할 수 없다. P14는 그 증거가 생기기 전에 닫히지 않는다.
- P10은 `pending_confirmation`을 계산 결과로 쓰지 않는 계약만 강화했다. 실제 다섯 상태 화면·API 응답은 D-17 승인 표본 뒤 별도 증거다.
- P01·P03·P10·P14·P17은 T-OP-08이 행의 구현 과제 전부와 실제 완료 증거를 확인할 때만 닫힌다. 이 기록은 어떤 행도 닫지 않는다.

[결정](../../../docs/decisions/audit9-09-row-task-mismatch.md) · [감리 기록](../../../docs/blueprint/audits/2026-12-08_row_task_mismatch.md)
