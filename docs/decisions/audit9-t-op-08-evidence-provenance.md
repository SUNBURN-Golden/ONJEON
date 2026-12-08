# Audit 9 결정 — T-OP-08 완료 증거의 출처 레코드

Decided by Claude (ONJEON autoloop, 2026-12-08); reversible.

**Decision:** 출시 준비 판정기의 완료 증거 단위를 "비어 있지 않은 파일"에서 검토된 출처 레코드로 바꾼다. `docs/release-readiness/evidence/readiness.json`의 `evidence_records`는 증거 ID마다 `kind`, 비시험 `release_id`, Git 고정 R2 원본 목록(`docs/blueprint/validation/source_checks/archive_listing_raw.json`)에 있는 `raw_asset_sha256`, `producing_task`, `environment`, `origin`, `path`를 기록한다. 판정기는 `environment=test`·`origin=fixture`·목록 밖 원본 해시·행에 연결되지 않은 생산 과제·09에 선언되지 않은 증거 ID를 거부하고 해당 행·기능을 연다. 09_제품목적_대응표에 `증거 ID` 열을 추가해 P01~P20 행마다 `E-P<nn>` 네임스페이스를 고정하고, 행이 참조하는 모든 증거와 수락 로그가 그 네임스페이스(또는 공유 `E-SHARED-` 접두)의 레코드를 가리키게 한다. 수락 로그는 `kind: "acceptance_log"` 레코드여야 한다.

**Why:** Audit 9 finding은 판정기가 증거 로그의 존재만 확인하고 출처를 확인하지 않는다고 지적했다. T-OP-08의 작성자는 `docs/release-readiness/**`를 모두 쓸 수 있고 09에는 행→증거 ID 연결이 없어, 픽스처·복사한 시험 로그·자기 감리 파일을 행 완료 증거로 제출해도 판정기가 구분하지 못했다. 기존 판정기는 이미 `environment=test`와 `origin=fixture` 문자열을 일부 산출물에서 거부했지만, P04·P06·P07·P08·P10의 행별 추적 밖에서는 경로와 로그 존재만 검사했다. 원본 해시를 Git 고정 R2 목록에 묶고 생산 과제를 행의 구현 과제로 제한하면, 자료의 출처와 검토 대상 행을 판정기가 명시적으로 대조할 수 있다.

**Options:** ['행별 완료 증거마다 kind·비시험 release_id·고정 R2 원본 해시·producing_task 레코드를 요구하고 09에 증거 ID 열을 둔다. 채택.', '다섯 특수 행에만 출처 레코드를 요구하고 나머지 행은 파일 존재 검사를 유지한다. 기각: finding의 자기 작성 경로가 그대로 남는다.', '파일 해시만 등록하고 원본 대조를 사람 검토에 맡긴다. 기각: 판정기가 출처를 기계적으로 확인하지 못한다.']

**적용 및 검증.** [판정기](../../tools/release_readiness/check.py)는 `evidence_records`의 형식 오류·중복 경로·미등록 과제를 입력 오류(종료 2)로, 출처 규칙 위반을 해당 항목 open(종료 1)으로 처리한다. [09](../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 P01~P20 행은 `E-P01`~`E-P20` 증거 ID를 가지며, [T-OP-08](../../docs/blueprint/proposals/설계검토_결과/tasks.json)의 outputs·done_criteria·tests와 [03_작업명세](../../docs/blueprint/proposals/설계검토_결과/03_작업명세.md)에 같은 계약을 등록했다. [등록 형식](../../tools/release_readiness/README.md#evidence-provenance-records)과 [BLUEPRINT §9.5](../BLUEPRINT.md#95-제품-완료와-개별-작업-완료-adr-0019adr-0022)를 함께 갱신했다.

[회귀 시험](../../tools/tests/test_release_readiness.py)은 정상 레코드로 20행·64기능이 닫히는지, 그리고 다음 변이가 해당 행을 다시 여는지 확인한다: 출처 레코드 누락, `environment=test`, `origin=fixture`, `rel:case-r26`/비정규 release ID, 고정 목록에 없는 원본 해시, 행에 연결되지 않은 producing_task, 다른 행 네임스페이스의 증거 ID, 선언된 ID 누락, 수락 로그의 잘못된 kind, 생산 과제와 다른 과제 디렉터리 경로. 형식 오류·중복 경로·미등록 과제·09 증거 ID 열 누락·중복/네임스페이스 위반 ID는 종료 2로 실패한다. [진행 보고서 시험](../../tools/tests/test_purpose_progress.py)도 같은 레코드를 사용한다. 실행 기록은 [Audit 9 증거](../../tools/evidence/audit9-t-op-08-evidence-provenance/README.md)에 남겼다.

실제 등록부는 여전히 비어 있으므로 판정기는 종료 1, P01~P20 open 20·closed 0, 기능 open 64·closed 0을 보고한다. 이 결정은 판정기와 계약만 강화하며 실제 공시·검수·표본·화면 증거를 만들거나 P행을 닫지 않는다. 개인 가입내역 표본은 공개 R2 목록에 원본 해시가 없으므로, P07·P10의 실제 증거 등록 형식은 승인된 개인 처리 환경의 원본 해시를 어떻게 고정할지 결정할 때 재검토한다.

**Revisit if:** D-17 승인 표본의 비공개 원본 해시를 고정하는 별도 목록이 생기거나, 공시·릴리스 원본 보관 목록이 `archive_listing_raw.json`에서 교체되거나, R2 목록 규칙(`key-sha256-v1`)이 바뀔 때.
