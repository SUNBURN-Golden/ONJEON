# Audit 9 결정 — 과거 판본·두 경로 AI 분모 조사·일일 확인 달성률 계약

Decided by Claude (ONJEON autoloop, 2026-12-08); reversible.

**Decision:** 작업 계약에 네 가지를 넣는다. (1) `T-DT-04`가 판매 중 목록과 판매 중지·과거 판본·개정 이력 목록을 각각 열거하고 `history-editions-enumerated`를 수락 시험으로 갖는다. 한 목록에 있다/없다는 판매 상태의 증거가 아니며 `99999999`·표시값 불일치는 `conflicting`으로 남긴다. (2) ADR-0006 §6의 두 조사 에이전트·대조 에이전트를 `T-DT-07`로 신설한다. 서로 다른 두 경로(감독기관·협회 목록, 보험사 공시실 목록)의 `DiscoveryManifest`를 보존하고, 두 경로의 일치·신규 발견 0건·포획 추정으로 누락 없음·완전성·"전수"를 판정하지 않는다. (3) `T-AP-04`는 독립 경로의 `denominator_basis`를 요구하고 자기 참조 분모(탐색 결과를 그대로 쓰는 분모)와 독립 경로 하나뿐인 분모를 I17 근거로 인정하지 않는다. (4) `T-DT-05`와 `daily-ops` 기능은 **일일 확인 달성률**을 성공 확인 소스 수 / 확인 대상 등록 소스 수로 측정하고 실패·미시도·차단을 분리해 공개한다. `tools/ci/check_history_denominator.py`와 CI `design-specs`가 이 요구를 정적으로 검사한다.

**Why:** Audit 9 finding은 어떤 과제도 과거·판매 중지 판본을 다루지 않고(P01, BLUEPRINT §7.1), ADR-0006 §6의 두 에이전트 AI 분모 조사가 없어 I17의 "전수"가 자기 참조 분모만 갖게 되며, M3의 "일일 확인 달성률"이 어디에도 없다고 지적했다. BLUEPRINT §7.2와 SYSTEM_CONTRACT §6.1은 이미 두 경로 대조를 요구하지만 작업 계약에 수락 시험이 없으면 구현을 통과시키지 못한 채 끝낼 수 있다.

**Options:** ['"종료 증거"를 과거 판본 열거로 해석하고 두 경로 조사는 문서 설명에만 둔다. 기각: 과제 수락 시험이 없어 같은 공백이 재발한다.', '과거 판본 열거를 T-DT-04에 넣고, 두 경로 AI 조사도 T-DT-04에 합친다. 기각: AI 게이트웨이·대조 에이전트 의존과 별도 실데이터 관문이 한 과제에 섞인다.', 'T-DT-04를 판본 열거로 명시하고, 두 경로 조사는 O19로 차단되는 T-DT-07로 분리하며, T-AP-04·T-DT-05에 독립 분모 근거와 일일 달성률 수락 시험을 둔다. 채택.']

**적용 및 검증.** `tasks.json`(T-DT-04·T-DT-05·T-AP-04 갱신, T-DT-07 신설), `03_작업명세`, `09_제품목적_대응표` P01, `02_구현계약` coverage-status, `SYSTEM_CONTRACT` §6.1·§6.2, `BLUEPRINT` §7.1·I17·M3을 갱신했다. `check_product_purpose`와 기존 상태·게이트 회귀 시험도 새 O19 사용자와 16개 필수 시험 ID에 맞췄다. [검사기](../../tools/ci/check_history_denominator.py)는 `HISTORY-EDITIONS`·`AI-DENOM-SURVEY`·`DENOM-BASIS`·`DAILY-RATE`·`PURPOSE-P01` 규칙과 13개 변이 selftest를 가진다. [감리 기록](../blueprint/audits/2026-12-08_plan_history_denominator_gaps.md) · [Audit 9 회귀 시험](../../tools/tests/test_audit9_history_denominator.py) · [실행 기록](../../tools/evidence/audit9-plan-history-and-denominator-gaps/README.md).

| 실행 | 결과 |
|---|---|
| `python3 -I tools/ci/check_history_denominator.py --selftest` | 13개 위반이 의도한 규칙으로 실패, 정상 1개 통과 |
| `python3 -I tools/ci/check_history_denominator.py` | 종료 0 |
| `python3 -I tools/ci/check_bootstrap.py --strict-paths` | 종료 0 |
| `python3 -I tools/ci/check_product_purpose.py` | 종료 0 |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 기계 47/47 · 존재 72/72 |
| `python3 -m unittest discover -s tools/tests` | 1,941개 중 1,935개 통과, 6개 건너뜀 |
| `cargo test --all --locked --offline` | 종료 0 |

이 결정은 계획·수락 기준만 바꾼다. 실제 공시 수집, 두 경로 AI 조사, 과거 판본 열거, 일일 달성률 측정을 실행하지 않았고 P01·M3의 완료 증거를 대신하지 않는다. O19 전에는 픽스처·확보한 공시 진입점으로 경로·시험만 한다.

**Revisit if:** O19 국내 IP 환경이 준비되어 실제 분모 조사가 시작되거나, ADR-0006 §6의 조사 방식이 새 ADR로 바뀌거나, `/coverage` 응답 스키마가 `denominator_basis`·`daily_check_rate`를 다른 이름으로 확정할 때.
