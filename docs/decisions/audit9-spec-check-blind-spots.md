# Audit 9 결정 — 설계 검사기가 09 §6 ID·비-Cargo manifest·증거 내용을 본다

Decided by Claude (ONJEON autoloop, 2026-12-08); reversible.

**Decision:** 설계 묶음의 자체 검사기 `검증/spec_check.py`를 세 방향으로 넓힌다. (1) G12가 09_제품목적_대응표 §6의 제품 목적 시험 ID 열아홉 개를 과제 `required_test_ids` 등록 검사에 포함하고, G12c가 §6 원문 ID 집합·정적 목록·과제 등록을 대조해 §6이 바뀌거나 읽히지 않으면 실패한다. (2) G17이 `Cargo.toml`·`Cargo.lock`만이 아니라 `package.json`·`package-lock.json`·`pnpm-lock.yaml`·`yarn.lock`·`pubspec.yaml`·`pubspec.lock`·`pyproject.toml`·`poetry.lock`·`go.mod`·`go.sum`까지 공용 manifest·lockfile로 보고, 허용 경로가 닿는 파일이 `conflict_paths`에 잠겨 있는지 검사한다. manifest를 하나도 찾지 못하면 통과가 아니라 실패다. (3) G20이 `evidence`의 truthy 여부만 보지 않고, 관찰 가능한 산출물·실행을 가리키는 문자열인지, `fixture_only`·`origin=fixture`·합성 픽스처·시험 전용·미확보 사유·TBD/TODO/추후/예정만으로 완료를 주장하지 않는지, `tasks`가 실재 과제 목록이고 `acceptance_tests`가 비어 있지 않은 문자열 목록인지 검사한다. 제외 기능은 승인된 범위 결정 문자열을 요구한다. 같은 결정에서 `tasks.json`의 해당 과제 `conflict_paths`에 새로 검사된 manifest·lockfile 18개를 등록하고, `03_작업명세.md:3`의 schema 표기를 0.3으로, README §2와 02의 수치를 보존 로그·온톨로지 결과에 맞춘다.

**Why:** Audit 9 finding은 설계 검사기가 쉬운 절반만 본다고 지적했다. G12는 02 계약 필수 ID만 확인해서 09 §6의 제품 목적 시험 ID가 설계 묶음 자체 검사 밖에 있었고, 별도 `tools/ci/check_product_purpose.py`만 그 등록을 지켰다. G20은 `f.get("evidence")`가 truthy하면 통과해서 픽스처 통과나 "미확보 사유 기록"도 완료 증거로 읽힐 수 있었으며, 비문자열 값도 통과했다. G17은 이름과 달리 Cargo만 잠가서 npm·Flutter manifest를 고칠 수 있는 과제가 `conflict_paths` 없이 병렬 실행될 수 있었다. 문서 수치(README 39/39·59/59, 온톨로지 24/24)와 schema 0.2 표기는 실제 로그·파일과 달랐다. 이 검사들이 제품 완료를 판정하지는 않지만, 완료 증거와 병렬 실행 경계를 사람이 매번 다시 읽어야 하는 상태를 줄인다.

**Options:** ['G12/G12c·G17·G20을 검사기와 계약에 반영하고 새 수치·schema를 문서에 맞춘다. 채택.', 'G12는 그대로 두고 `check_product_purpose.py`를 CI에 추가하는 것으로 충분하다고 본다. 기각: 설계 묶음 자체 검사기(G12)는 여전히 09 §6 ID를 보지 않는다.', 'G17은 Cargo만 유지하고 npm·Flutter manifest는 리뷰가 본다. 기각: finding의 병렬 실행 경계가 기계 검사 밖에 남는다.', 'G20은 evidence 문자열 길이만 본다. 기각: 픽스처·미확보 사유만 적은 증거가 계속 통과한다.']

**적용 및 검증.** [검사기](../../docs/blueprint/proposals/설계검토_결과/검증/spec_check.py)는 G12·G12c·G17·G20을 위 계약으로 검사한다. [tasks.json](../../docs/blueprint/proposals/설계검토_결과/tasks.json)에는 새로 검사된 manifest·lockfile이 `conflict_paths`로 등록됐다. [03_작업명세](../../docs/blueprint/proposals/설계검토_결과/03_작업명세.md)는 schema 0.3을, [README §2](../../docs/blueprint/proposals/설계검토_결과/README.md#2-검증-실행-기록)는 현행 보존 로그(기계 48/48·존재 91/91)와 온톨로지 25/25를 인용한다. [Audit 9 감리 기록](../blueprint/audits/2026-12-08_spec_check_blind_spots.md)과 [실행 증거](../../tools/evidence/audit9-spec-check-blind-spots/README.md)에 명령·로그를 남겼다. [회귀 시험](../../tools/tests/test_audit9_spec_check_blind_spots.py)은 09 §6 ID별 등록 삭제, §6 추가·삭제·읽기 실패, 비-Cargo manifest 미잠금, 빈/픽스처/미확보 사유 증거, 빈 수락 시험, 실재하지 않는 과제, 근거 없는 제외, 문서 수치 불일치를 각각 실패시킨다. 실행 결과 `spec_check.py`는 기계 48/48·존재 91/91 전체 통과, `tools/tests` discovery 1,987개 통과(건너뜀 6개), `tools/ci/tests` 26개 통과다.

이 결정은 검사기·계약·문서의 정적 정합성만 강화한다. 09 §6 시험의 실제 실행, 실제 공시·화면·릴리스 완료 증거, 온톨로지 실행기 재실행, P행 닫힘을 대신하지 않는다.

**Revisit if:** 09 §6의 시험 ID 집합이 바뀌거나(이때 G12·G12c 목록도 함께 고친다), 새 생태계의 manifest·lockfile이 저장소에 들어오거나, 완료 증거가 파일 경로·출처 레코드 형식으로 바뀌어 G20의 문자열 검사로는 부족해질 때.
