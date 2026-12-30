# Audit 9 행 완료 증거 — 과제·시험·어휘 불일치

노드 `audit9-09-row-task-mismatch` · 2026-12-08 · 09 P01·P02·P03·P10·P14·P17

## 1. 지적

Audit 9 finding은 09_제품목적_대응표의 행 완료 증거가 그 행의 구현 작업·수락 시험·어휘 정본과 어긋난 여섯 곳을 지적했다.

1. P01은 "과거 판매본이 가입일로 선택되는 E2E(Q10)"를 완료 증거로 두었지만, Q10 입력 단계 시험을 구현하는 `T-TW-01`이 행에 없었다.
2. P02는 `acquisition-reason-not-counted`(T-DT-04)와 `coverage-status-counts-acquired-only`(T-AP-04)를 인용했으나, 그 소유 과제가 행의 구현 작업 목록에 있는지 검사하는 장치가 없었다(당시 행에는 두 과제가 있었지만, 이 연결은 정적으로 고정되지 않았다).
3. P03은 화면 열에 "담보 상세의 릴리스·정정 표시"를 두었지만 모바일 상세 화면 과제 `T-MB-02`가 구현 작업 목록에 없었다.
4. P14는 "S1 (b) 실제 데이터 관문" 기록을 완료 증거로 두었지만 그 관문 과제 `T-OP-02`가 행에 없었다.
5. P17은 네 결과를 `keep`·`no_add`·`hold`·`review_add`로 적으면서 시험 이름과 설명은 네 번째를 `unknown`으로 썼다. `unknown`은 `need_verdict` 값이 아니라 이유의 `statement_kind`다.
6. P10과 `tasks.json`의 `home` 기능은 "가입내역 상태 네 가지"라고 썼지만, 어휘 정본 `policy_holdings_status`는 `confirmed`·`pending_confirmation`·`none_declared`·`unknown`·`skipped` 다섯 값을 정의한다.

## 2. 변경

| 위치 | 변경 |
|---|---|
| 09 P01 | 구현 작업에 `T-TW-01` 추가. Q10 완료 증거와 입력 단계 과제 연결 |
| 09 P02 | T-DT-04·T-AP-04와 인용 시험의 소유 관계를 검사기로 고정. 행 자체는 두 과제를 유지 |
| 09 P03 | 구현 작업에 `T-MB-02` 추가. 공개 웹 `T-WB-01`과 모바일 상세 `T-MB-02`가 릴리스·정정 표시를 함께 맡는다 |
| 09 P14 | 구현 작업에 `T-OP-02` 추가. 완료 증거의 S1 (b) 관문과 과제 연결 |
| 09 P17·tasks.json `T-AP-09` | 시험 ID를 `need-flow-keep-addnone-hold-reviewadd`로 바꾸고 네 `need_verdict` 결과를 검사. `unknown`은 `statement_kind`로만 명시 |
| 09 P10·tasks.json `home` | "가입내역 상태 다섯 가지"와 `integration_test home_states_5`로 맞추고, `pending_confirmation`은 계산 결과로 쓰지 않음을 명시 |
| `tools/release_readiness/check.py` | P10 상태 목록을 `policy_holdings_status` 어휘에서 읽고, `pending_confirmation`을 포함한 다섯 상태의 API·화면 일치를 요구. 증거 역할 이름을 `holdings_states_api`·`holdings_states_screens`로 변경 |
| `tools/release_readiness/README.md`·`tools/tests/test_release_readiness.py` | 다섯 상태 계약과 변이 시험 갱신 |
| `BLUEPRINT`·`REQUIREMENTS`·`SYSTEM_CONTRACT`·`ADR-0023` | P10의 "네 상태"를 다섯 상태로 정정 |
| `tools/ci/check_product_purpose.py` | P01·P03·P14의 필수 증거 소유 과제를 추가 |
| `tools/ci/check_row_task_links.py` (신설) | 행 증거가 인용하는 과제·시험 소유자, Q10, `need_verdict`, 가입내역 상태 수를 정적으로 검사 |

## 3. 검사

`tools/ci/check_row_task_links.py`는 09·`tasks.json`·`vocabulary.json`·판정기만 읽는다. 규칙은 다음과 같다.

| 규칙 | 검사 |
|---|---|
| `ROW-EVIDENCE-TASK` | 행 완료 증거가 이름으로 인용한 모든 `T-xx-nn`이 그 행의 구현 작업 목록에 있음 |
| `ROW-EVIDENCE-TEST` | 행이 인용한 등록 시험 ID를 그 행의 과제가 구현함. `` `시험`(T-xx-nn) `` 표기의 소유 과제가 그 시험을 등록함 |
| `ROW-Q10` | P01의 Q10 증거에 `T-TW-01`이 있고 `T-TW-01` 완료 기준이 Q10을 명시함 |
| `ROW-NEED-VERDICT` | T-AP-09의 need-flow 시험이 `need_verdict` 정본 값 넷을 모두 덮고, `unknown`을 결과로 쓰지 않음 |
| `ROW-HOLDINGS-STATES` | "가입내역 상태 N 가지"·`home_states_N`·판정기의 P10 상태가 `policy_holdings_status` 값 수와 같고, P10 증거가 모든 값을 명시함 |

`--selftest`는 8개 변이를 각각 의도한 규칙으로 실패시킨다. CI `design-specs`가 selftest와 본 검사를 실행한다. 회귀 시험은 `tools/tests/test_audit9_row_task_links.py`이고, 판정기의 다섯 상태는 `tools/tests/test_release_readiness.py`가 어휘 정본과 대조한다. [결정](../../decisions/audit9-09-row-task-mismatch.md) · [실행 기록](../../../tools/evidence/audit9-09-row-task-mismatch/README.md).

## 4. 말하지 않는 것

이 기록은 계획·수락 기준과 정적 검사의 수정이다. 실제 Q10 E2E, 모바일 릴리스·정정 표시, S1 (b) 실제 데이터 관문, 필요성 판단 실제 흐름, 가입내역 다섯 상태 화면을 실행하거나 관찰하지 않았다. 등록부가 비어 있으므로 판정기는 계속 P01~P20 open을 보고하며, 이 변경은 어떤 P 행도 닫지 않는다.
