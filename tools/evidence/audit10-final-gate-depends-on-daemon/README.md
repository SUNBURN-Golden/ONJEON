# Audit 10 최종 관문과 데몬 — 제품 증거 관문

노드 `audit10-final-gate-depends-on-daemon` · 2026-12-09 · 계약·결정 문서 검증 기록

이 기록은 **계약과 문서**를 검증한다. T-OP-09 실제 VM 재실행, P01~P20의 실제 출시 증거, 어떤 행의 완료도 대신하지 않는다. 최종 관문 T-OP-08은 계속 09의 실제 증거로 판정한다.

## 1. 지적과 수정

| 지적 | 수정 |
|---|---|
| 09 §5는 데몬(T-OP-00·T-OP-09)을 개발 도구라 하는데 T-OP-08(최종 관문)이 두 과제를 선행으로 둔다는 전제 | 현행 `tasks.json`의 T-OP-08 `prereq_tasks`는 T-OP-07·T-KN-14·T-CT-07·T-CT-09뿐이다. 두 데몬 과제는 `axis5_record_sources`로만 인용되고 병합·재실행을 기다리지 않는다. 이 계약을 회귀 시험으로 고정 |
| `audit1-serial-daemon-prerequisite.md`와 `audit5-product-freeze-vs-daemon-gate.md`가 T-OP-08이 두 데몬 과제를 선행으로 둔다고 현행 계약과 다르게 적음 | 2026-12-09 정정 문단 추가. Audit 9의 2026-12-01 갱신이 이미 제거했음을 명시하고 현행 선행 목록을 적음 |
| 새 데몬 작업을 계속할지 | 첫 수직 슬라이스가 실제로 시작될 때까지 동결. V1 미통과(8/14) 동안은 V1 종료 → T-DT-01/02 → T-KN-04-07 → T-AP-01-03 → T-MB-01/02 순서. 재현된 제품 차단 결함의 최소 수정과 회귀 시험만 예외 |
| 4.8배 투입 비율 | 기록된 원시 행 수로는 재현되지 않는다(데몬 12,238행 대 제품 18,188행, 0.67배). 정의 없는 수치를 관문으로 쓰지 않고, 제품 우선순위 근거로만 사용 |

계약 정본은 [tasks.json](../../../docs/blueprint/proposals/설계검토_결과/tasks.json), [09](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md), [BLUEPRINT](../../../docs/BLUEPRINT.md)다. 결정은 [Audit 10](../../../docs/decisions/audit10-final-gate-depends-on-daemon.md)과 [Audit 9](../../../docs/decisions/audit9-daemon-in-final-gate.md)에 있다.

## 2. 검사

[`tools/tests/test_audit10_final_gate_depends_on_daemon.py`](../../tests/test_audit10_final_gate_depends_on_daemon.py)는 계약·09·결정 문서·동결 결정을 읽고 다음을 검사한다.

| 검사 | 확인 |
|---|---|
| 최종 관문 선행 | T-OP-08 `prereq_tasks` = 네 제품 과제, 데몬 과제 없음, `decision_gates`에도 데몬 없음 |
| 전이 선행 | T-OP-08의 선행 폐포 = 전체 과제 − T-OP-00·T-OP-09 |
| 축 5 기록 | `axis5_record_sources` 네 경로와 "병합이나 재실행을 기다리지 않는다" 문구 |
| 전체 과제 | 어떤 과제도 데몬 과제를 `prereq_tasks`로 두지 않음 |
| 09 §5·§6 | 데몬은 개발 도구, 네 제품 과제가 직접 선행, 데몬은 병합 상태와 관계없이 축 5 기록 |
| 결정 문서 | audit1·audit5의 낡은 문장이 현행으로 재주장되지 않고 2026-12-09 정정이 있음 |
| 결정 내용 | 제품 증거 관문·동결·V1 8/14·수직 슬라이스 순서·4.8배 caveat |
| 동결 근거 | audit6·audit7·audit8 동결 결정과 BLUEPRINT의 V1 8/14 |

## 3. 실행 결과

전체 출력은 아래 로그에 있다.

| 실행 | 결과 | 로그 |
|---|---|---|
| `python3 -m unittest -v tools.tests.test_audit10_final_gate_depends_on_daemon` | 10개 통과 | [targeted-tests.log](targeted-tests.log) |
| `python3 -m unittest -v tools.tests.test_purpose_progress` | 10개 통과 | [purpose-progress-tests.log](purpose-progress-tests.log) |
| `python3 -m unittest -v tools.tests.test_audit5_product_freeze_vs_daemon_gate tools.tests.test_pr_policy tools.tests.test_evidence_paths` | 관련 회귀 통과 | [related-tests.log](related-tests.log) |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 전체 통과 | [spec-check.log](spec-check.log) |
| `python3 -I tools/release_readiness/check.py ...` | 종료 코드 1, P행 20·기능 64 모두 열림 | [release-readiness.log](release-readiness.log) |
| `python3 -m unittest discover -s tools/tests` | 2,037개 중 2,031개 통과, 6개 건너뜀(788초) | [full-tools-tests.log](full-tools-tests.log) |
| `cargo test --all --locked --offline` | 575개 통과, 종료 0 | [cargo-test.log](cargo-test.log) |

전체 시험의 첫 실행에서 `test_purpose_progress`가 `progress.py` subprocess의 10초 제한을 넘겨 시간 초과로 보고됐다. 도구 자체는 실제 저장소에서 0.04초에 끝나며 단독·전체 재실행에서 통과했다. 순간적인 호스트 부하가 회귀 실패로 보이지 않도록 이 시험 모듈의 subprocess 제한을 다른 모듈과 같은 30초로 맞췄다. 검증 로직·기대값은 바꾸지 않았다.

## 4. 해석 제한

- 이 기록은 계약·문서 정합성 증거다. T-OP-09의 R6/R7/R9/R11/R21 PARTIAL과 05 §7 서명 부재는 축 5에 미검증으로 남고, 실제 VM 재실행이나 제품 완료 증거가 아니다.
- 출시 준비 판정기의 종료 코드 1은 P01~P20과 기능 64개가 실제 출시 증거로 닫히지 않았음을 뜻한다. 이 노드는 그 증거를 만들지 않는다.
- 첫 수직 슬라이스 순서는 계획이며, 실제 착수·V1 통과를 주장하지 않는다.
