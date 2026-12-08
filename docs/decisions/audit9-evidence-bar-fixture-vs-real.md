# Audit 9 결정 — 제품 완료에 필요한 공시 검수와 가입내역 표본

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-12-01 13:11 KST); reversible.

**Decision:** P06·P07·P08·P10은 모두 open으로 유지한다. P06은 D-02 충족 후 실제 공시 근거에 대한 서로 다른 2개 이상 모델 계열의 ReviewDecision, 서비스의 픽스처 거부, 보류 시 엔진 호출 0회를 입증해야 한다. P07은 D-17 충족 후 사용이 승인된 실제 가입내역 PDF 또는 판·담보·금액을 검증할 수 있는 비식별 사본으로, 사용자 확인값이 스냅샷과 계약 상세 화면까지 일치하고 모호한 매핑은 해당 결론만 보류함을 보여야 한다. P08은 실제 ReviewDecision에 연결된 릴리스 상품 트윈으로 감액·면책 경계일의 계산 결과를 모바일 화면까지 대조한다. P06·P08에는 개인 PDF가 필요 없다. P10은 P07의 승인 표본을 재사용할 수 있으며, 확인된 계약의 계산 결과와 가입내역 다섯 상태별 API 응답·화면을 대조하고 확인 전·미제출이 계산 결과나 0원·무보험으로 표시되지 않음을 확인한다.

**Why:** 09 §0은 실제 데이터·화면·출시 증거를 요구한다. tasks.json의 historical_fixture에는 is_service_evidence=false가 명시돼 있다. r26과 Q1–Q10은 회귀 증거이며, 합성 PDF 시험은 실제 가입내역의 판·담보·금액을 검증하지 않는다. P04의 label-kinds-complete도 fixture_assumption을 제외하고 라벨 종류별 accepted 주장과 실제 원문 basis·검수 기록을 확인해야 한다. 수정 전 readiness 검사 결과는 종료 코드 1, 20행 open·0행 closed였다. 수정 전 별도 메모리 시험에서 선행 과제를 충족한 것으로 두고 동일한 픽스처와 로그의 environment만 test에서 release로 바꾸자 대상 네 행이 모두 closed가 됐다. 당시 판정기는 증거 출처를 확인하지 않았다.

**Options:** ['행별로 실제 입력과 관찰 결과를 요구하고, 같은 표본·검수 기록은 출처를 추적할 수 있으면 재사용한다. 채택.', 'r26 21/21, Q1–Q10 골든, 합성 PDF E2E 통과로 행을 닫는다. 기각.', '네 행 모두에 개인 PDF와 별도의 신규 ReviewDecision을 일률적으로 요구한다. 기각.']

**적용 및 검증.** [09의 완료 증거 열](../blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)에 P04·P06·P07·P08·P10의 출처와 관찰 요건을 반영했다. T-OP-08 판정기와 진행 보고서는 같은 검사를 사용한다. [등록 형식과 확인 범위](../../tools/release_readiness/README.md#row-provenance).

[회귀 시험](../../tools/tests/test_release_readiness.py)은 선행 과제·병합 SHA·증거 파일·성공 로그를 모두 갖춘 임시 등록부에서 환경만 바꿔도 출처 없는 다섯 행이 계속 open인지 확인한다. 실제 공시 대신 픽스처를 표시한 경우, 한 라벨에만 fixture_assumption이 섞인 경우, test 결정 또는 모의 제공자 실행, 다른 표본·스냅샷·릴리스에 연결된 계산도 검사한다. 실행 명령은 `python3 -I -m unittest discover -s tools/tests -p test_release_readiness.py -v`다. 실제 등록부에서 `python3 -I tools/release_readiness/check.py`는 종료 코드 1, 제품 행 open 20·closed 0, 기능 open 64·closed 0을 보고했다. [시험 결과와 실제 등록부 판정 로그](../../tools/evidence/audit9-evidence-bar-fixture-vs-real/readiness.log).

[ADR-0023](ADR-0023-제품-완료-증거의-출처.md)과 BP-D-24에 행별 실증 기준을 채택했다. 판정기는 감사 해시와 함께 결정 ID·공시 원본·결과를 확인한다. P04는 승인 기록의 주장 ID·종류·조항과 basis를 대조한다. 서비스·개인 계약·모바일 보고서는 실행과 입력 식별자, 관찰 결과가 일치해야 해당 행을 닫는다. 등록된 행 추적을 고정하고 관찰 파일만 바꾸는 회귀 결과와 현재 등록부 판정은 [2차 수정 검증](../../tools/evidence/audit9-evidence-bar-fixture-vs-real/round2.md)에 기록한다.

3차 수정에서는 다섯 행의 지정 시험이 실행되어 통과했는지 로그에서 확인한다. P08은 공시 검수와 연결된 릴리스의 공유 ID 형식과 `released` 상태를 확인한다. P04는 가입 제약의 요약서를 교차 확인에만 쓰고, P06은 보류된 경로의 결정 ID와 해당 공시 원본을 감사 기록과 대조한다. [수정 전후 판정과 시험 결과](../../tools/evidence/audit9-evidence-bar-fixture-vs-real/round3.md)

4차 수정에서는 P06·P07·P08·P10 지정 시험의 출력마다 실행 ID와 입력 식별자를 관찰 보고서와 대조한다. P04는 C0 근거의 조항 구획을 본문 판에 잇는 현재 유효한 accepted `realizes` 주장을 같은 공시의 검수 감사에서 확인한다. [수정 전후 판정과 시험 결과](../../tools/evidence/audit9-evidence-bar-fixture-vs-real/round4.md)

5차 수정에서는 스키마 증거 시험이 실행 중인 작업 트리를 읽도록 수정했다. 다른 패키지 디렉터리에서 같은 시험 바이너리를 실행해 재현했다. [재현과 시험 결과](../../tools/evidence/audit9-evidence-bar-fixture-vs-real/round5.md)

7차 수정에서는 P04의 `label-kinds-complete` 시험 출력도 공시·검수 결정·승인 주장·`realizes`·확정 본문 판 식별자에 결합하고, C0 `realizes` 링크의 `origin=pipeline`·`review_decision` 승인과 확정(`confirmed`) `TermsEdition` 해석을 검사하며, P08 모바일 시험 출력과 관찰 보고서의 `publication_state: released`를 요구한다. [수정 전후 판정과 시험 결과](../../tools/evidence/audit9-evidence-bar-fixture-vs-real/round7.md)

**Revisit if:** D-02·D-17 조건에 따라 실증 자료가 등록되면 T-OP-08이 승인 기록·검수 원장·원문과 화면을 대조하고 해당 행을 개별 재판정한다.
