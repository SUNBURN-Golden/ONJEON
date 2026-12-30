# Audit 8 ADR 상태와 객체 저장소 대조

2026-12-01 KST · `audit8-adr-status-sweep`

| 지적 사항 | 대조 결과 |
|---|---|
| ADR-0002 합성 픽스처 우선 | BLUEPRINT의 M0 합성 규칙 기반과 ADR-0020의 로컬 검증 범위에 맞춰 개발·검증 기준으로 채택 상태를 기록했다. 최초 픽스처 수량은 당시 구성 목표다. 실제 공시 검증과 관통 시험은 V1·M2, 출시 완료는 09의 증거를 적용한다. [ADR-0002](../../decisions/ADR-0002-합성-픽스처-우선.md) · [마일스톤](../../BLUEPRINT.md#92-마일스톤) |
| ADR-0003 단일 계산 엔진 | BLUEPRINT §4·§7.2의 현행 계산 기준으로 채택 상태를 기록했다. 시나리오 API가 트윈 런타임에 위임하고 트윈 런타임은 `packages/rules-engine`의 `Rule::evaluate`를 호출한다. 두 ADR의 상태는 설계도 채택 범위를 기록한다. [ADR-0003](../../decisions/ADR-0003-규칙-엔진-단일-구현.md) · [API](../../../services/scenario-api/src/lib.rs) · [트윈 런타임](../../../packages/twin-runtime/src/resolve.rs) |
| 로컬 MinIO 후보와 실제 Compose | 공개·개인 저장소 서비스에서 각각 SeaweedFS를 실행하도록 선언한 Compose에 맞춰 ADR-0001과 BLUEPRINT를 갱신했다. 허용 경로 밖인 제3부 §48.2의 후보 표기는 BLUEPRINT §7.3과 README에서 이력으로 안내한다. [ADR-0001](../../decisions/ADR-0001-기술-스택.md) · [Compose 정의](../../../infra/compose/docker-compose.yml) · [제3부 §48.2](../../masterplan/ONJEON_Masterplan_v0.4_제3부_구현계획.md#482-후보-스택) |
| AWS S3와 Cloudflare R2의 지위 | BLUEPRINT §5.1·§7.2에서 현행 보관소 근거를 ADR-0016으로 연결했다. §7.3과 결정 원장은 ADR-0015의 제공자·S3 고유 설정이 대체된 이력과 유지되는 보존 규칙을 기록한다. [BLUEPRINT §7.2](../../BLUEPRINT.md#72-방식) · [결정 원장](../DECISIONS.md) |

BLUEPRINT §11의 결정 색인과 문서 머리말에 같은 대조일(2026-11-30 UTC)을 기록했다.

## 실행 증거

| 검사 | 결과 |
|---|---|
| `test_audit8_adr_status_sweep.py`와 `test_storage_provider_docs.py` | 수정 전 8개 시험에서 상태·참조 불일치 검출. 수정 후 23개 통과. 개인 저장소 서비스에 MinIO 이미지 덮어쓰기를 주입한 변이도 검출 |
| `python3 -m unittest discover -s tools/tests -v` | 온톨로지 실행기 지정 후 1,843개 실행, 1,837개 통과, 6개 조건부 건너뜀(로컬 원본 보관 자료가 필요한 시험 5개와 구형 botocore용 시험 1개) |
| `python3 -I tools/blueprint_status.py`, `tools/blueprint_counts.py`, `tools/registry_check.py`, `tools/vocab_check.py`, `tools/validation_check.py --selftest` | 결정 파일 44건 대조, 등록 수·원장·어휘 검사 통과, 변조 40건 검출 |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | 566개 통과, 1개 ignored. `cargo fmt --all -- --check`와 `cargo clippy --locked --all-targets --offline -- -D warnings` 통과 |
| 독립 Cargo 시험 `--locked --offline` | 규칙 키 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v`, `python3 -I -m unittest discover -s tools/ci/tests -v` | 실행기 검증 84개, CI 검사기 21개 통과 |
| `packages/schemas/codegen/build_check.sh`와 `check_compat.sh --latest` | Rust·TypeScript·Dart 빌드/계약 검사와 호환성 회귀 3개 통과. 이전 `contracts-*` 태그가 없어 실제 태그 대조 대신 삭제 변이 자체 시험을 실행했다 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | ShellCheck 포함 정적 시험 41개 통과. Docker Compose가 없는 환경에서 이번 실기동은 `LIVE: SKIPPED`. 기존 실행은 [2026-11-30 병합 구성 실기동 기록](../../../tools/evidence/audit8-raw-bucket-immutability-probe/compose-merge.log)을 참조 |
| 설계 묶음 `spec_check.py`와 `ontology_check.py` | 기계 검사 47/47, 존재 검사 72/72와 온톨로지 사례·자체 시험 통과 |

## main 병합 후 재검증

BLUEPRINT에 main의 계층·마일스톤 현황과 종료 조건, 이 작업의 ADR 상태와 저장소 근거를 함께 반영했다. 두 변경 범위를 머리말에 표시하고 §11 색인을 합쳐진 ADR·DEC 44건으로 다시 생성했다.

| 검사 | 결과 |
|---|---|
| ADR·보관소·BLUEPRINT 현황 및 결정 색인 회귀 | 70개 통과 |
| `python3 -m unittest discover -s tools/tests -p test_verify_sources_fetch.py -v` | main의 리다이렉트 공통 제한과 저장 경로 검사 포함 34개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,847개 실행, 1,841개 통과, 기존 조건부 건너뜀 6개. 온톨로지 임시 파일 시험은 OS 기본 임시 디렉터리로 재실행했다. 로컬 원장 응답 읽기 제한에 걸렸던 시험은 단독과 전체 재실행에서 모두 통과했다 |
| README의 Rust 시험, 형식 검사·Clippy | 작업 공간 566개 통과, 기존 1개 ignored. 규칙 키 순서·시나리오 API·온톨로지 실행기 각각 2개·4개·4개 통과. 형식 검사·Clippy 통과 |
| 계약 생성·호환성 | Rust·TypeScript·Dart 빌드와 계약 시험 158개 통과. 이전 `contracts-*` 태그가 없어 삭제 변이 자체 시험으로 검사 |
| `bash infra/compose/smoke.sh` | 격리된 Docker 26.1.5·Compose 2.26.1에서 정적 시험 41개 통과. 처음 사용한 Docker 저장소에서 여유 공간이 SeaweedFS의 1% 기준 아래로 내려가 쓰기가 실패했다. 작업 트리의 임시 Docker 저장소를 비우고 overlay2에서 재실행해 DB·객체 저장소의 영역 격리, 재쓰기 412 및 앱 쓰기·삭제 거부 403, 파생·개인 버킷의 바이트 대조, 이전 볼륨 보존과 시험 자원 제거를 확인했다. `LIVE: PASSED` |
| 데몬 실행기·CI 검사기·문서 복원 호스트 시험 | 각각 84개·21개·20개 통과. 호스트 Poppler 버전에 따른 문서 복원 실행 클래스 1개 건너뜀 |
| 설계도·원장·검증 자료·워크플로 검사, 온톨로지·설계 묶음 검사, 데몬 dry run | 모두 통과. 현재 결정 색인 44건 일치, 검증 자료 변조 40건 검출, 설계 묶음 기계 검사 47/47 및 존재 검사 72/72 |

P02·P03의 보관소 계약과 P08·P14의 계산 경계에 연결되는 문서·회귀 증거다. 각 제품 목적 행의 완료는 실제 수집·보존, 릴리스 상품 트윈과 화면 근거 사슬을 확인해 판정한다. [09_제품목적_대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
