# Audit 9 계획 공백 — 과거 판본·두 경로 분모 조사·일일 확인 달성률

노드 `audit9-plan-history-and-denominator-gaps` · 2026-12-08 · P01·M3 · ADR-0006 §6 · BLUEPRINT §7.1·§7.2

## 1. 지적

Audit 9 finding은 작업 계약의 네 공백을 지적했다.

1. 어떤 과제도 과거·판매 중지 판본을 다루지 않았다. `T-DT-04`의 "종료 증거"는 목록 종료 증거로 읽힐 뿐, 판매 중지·개정 이력 열거를 요구하지 않았다(P01, BLUEPRINT §7.1).
2. ADR-0006 §6이 요구하는 서로 다른 경로의 조사 에이전트 둘과 대조 에이전트가 작업 계약에 없었다. 그래서 I17의 "전수"는 크롤러가 발견한 항목을 그대로 분모로 쓰는 자기 참조 분모만 가질 수 있었다.
3. M3의 "일일 확인 달성률"이 `tasks.json`·기능 수락 시험·계약 문서 어디에도 없었다.
4. 09 P01은 과거 판매본을 말했지만, 그 완료 증거와 수락 시험이 위 공백을 닫지 못했다.

## 2. 변경

| 위치 | 변경 |
|---|---|
| `tasks.json` `T-DT-04` | 판매 중·판매 중지·과거 판본·개정 이력 열거를 이름·완료 기준에 명시. 한 목록의 존재/부재는 판매 상태 증거가 아니며 `99999999`·표시값 불일치는 `conflicting`. 시험 `history-editions-enumerated` 등록 |
| `tasks.json` `T-DT-07` (신설) | ADR-0006 §6의 서로 다른 두 경로 조사 에이전트·대조 에이전트. 경로별 `DiscoveryManifest` 보존. 일치·신규 발견 0건·포획 추정으로 완전성·"전수" 판정 금지. `real_data` 관문 O19. 시험 `denominator-two-path-survey`·`denominator-agreement-not-completeness` |
| `tasks.json` `T-AP-04` | `T-DT-07` 선행. `denominator_basis`가 독립 경로를 포함하고 자기 참조 분모를 인정하지 않는다. I17 "전수" 린트 유지. 시험 `coverage-denominator-basis-independent` |
| `tasks.json` `T-DT-05` | 일일 확인 달성률 = 성공 확인 소스 수 / 확인 대상 등록 소스 수. 실패·미시도·차단 분리. 시험 `daily-check-achievement-rate` |
| `feature_registry` | `denominator`에 T-DT-07 추가, `scope`·`daily-ops`·`collect`·`web-coverage` 수락 시험·증거 갱신 |
| `09_제품목적_대응표` P01 | T-DT-07 연결, 판매 중지·과거 판본·두 경로 `DiscoveryManifest`·일일 확인 달성률·새 시험 ID를 완료 증거에 추가 |
| `02_구현계약` | `/v1/coverage-status` 응답에 `denominator_basis`·`daily_check_rate`, 자기 참조 분모 금지 |
| `SYSTEM_CONTRACT` §6.1·§6.2 | 두 경로 `DiscoveryManifest`·자기 참조 분모 금지·판매 상태 증거 구분, 일일 확인 달성률 정의 |
| `BLUEPRINT` §7.1·I17·M3 | 계획 연결을 명시. I17·M3는 여전히 미구현·관문 미통과 |

## 3. 검사

`tools/ci/check_history_denominator.py`는 작업 계약과 09·02·SYSTEM_CONTRACT만 읽는다. 규칙은 `HISTORY-EDITIONS`, `AI-DENOM-SURVEY`, `DENOM-BASIS`, `DAILY-RATE`, `PURPOSE-P01`이며 13개 변이 selftest가 각 위반을 의도한 규칙으로 실패시킨다. CI `design-specs`가 selftest와 본 검사를 실행한다. [회귀 시험](../../../tools/tests/test_audit9_history_denominator.py) · [결정](../decisions/audit9-plan-history-and-denominator-gaps.md) · [실행 기록](../../../tools/evidence/audit9-plan-history-and-denominator-gaps/README.md).

## 4. 말하지 않는 것

이 기록은 계획·수락 기준의 수정이다. 실제 공시 수집, 과거 판본 열거, 두 경로 AI 조사, 일일 달성률 측정을 실행하지 않았다. O19 국내 IP 환경 전에는 픽스처·확보한 공시 진입점으로 경로·시험만 한다. P01·M3의 완료 증거, 실제 `/coverage` 응답, I17 구현 완료를 대신하지 않는다.
