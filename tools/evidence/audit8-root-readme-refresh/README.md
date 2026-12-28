# Audit 8 루트 README 검증

노드 `audit8-root-readme-refresh` · 기준 커밋 `496c4eb` · 2026-12-01 KST.

기준 커밋에는 이미 ADR 0001~0022, DEC 기록과 `tools/` 안내가 있었다. 남아 있던 `packages/schemas/`와 `infra/compose/` 항목을 추가하고, 공시 크롤러·Flutter 앱 골격·시나리오 계산 어댑터를 실제 경로에 연결했다. 시나리오 어댑터의 HTTP 라우팅과 전 상품 공시·트윈·소비자 화면의 연결은 미완료로 명시했다. ADR 원문은 설계도 §11의 색인에서, DEC 원문과 상태는 결정 디렉터리 색인에서 찾을 수 있다. [루트 README](../../../README.md) · [설계도 §11](../../../docs/BLUEPRINT.md#11-현재-위치) · [결정 색인](../../../docs/decisions/README.md).

## 회귀 검증

새 회귀 시험은 기준 README에서 누락된 디렉터리 두 곳과 크롤러·앱·어댑터 탐색 링크를 검출했다. 수정 후 집중 시험 17개가 통과했다. README 문자열에 기존의 부재 문구를 삽입하거나, ADR 목록을 0011까지만 남기거나, DEC 색인 링크 또는 `packages/schemas/`·`infra/compose/`·`tools/` 행을 하나씩 제거하면 해당 검사가 실패한다. [회귀 시험](../../tests/test_readme_index.py).

```sh
python3 -m unittest discover -s tools/tests -p test_readme_index.py -v
python3 -I tools/blueprint_status.py
python3 -I tools/ci/check_product_purpose.py
```

설계도 자동 색인은 ADR 22개와 DEC 22개를 파일과 대조했다. 제품 목적 정적 검사는 09의 P01~P20에서 작업·증거 소유자·필수 시험 ID의 연결을 확인했다. 첫 출시 완료는 09의 실제 공시·트윈·화면·출시 증거를 따른다. [09_제품목적_대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md).

## 프로젝트 시험

| 실행 | 관측 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -v` | 1,842개 실행, 1,836개 통과, 기존 선택 시험 6개 건너뜀. 이 작업 트리에서 빌드한 온톨로지 실행기를 `ONJEON_ONTOLOGY_RUNNER`로 지정 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 실행기 검증 84개 통과 |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | Rust 단위·통합·문서 시험 566개 통과, 기존 픽스처 재생성 시험 1개 ignored |
| `cargo test --manifest-path <경로>/Cargo.toml --locked --offline` | 순서 보존 시험(`packages/rules-engine/order-tests`) 2개, 시나리오 API(`services/scenario-api`) 4개, 온톨로지 실행기(`docs/blueprint/proposals/온톨로지/검증/runner`) 4개 통과 |
| `ONJ_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | ShellCheck 0.10.0 포함 정적 시험 41개 통과. Docker Compose가 없어 실제 기동 시험은 건너뜀 |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` | Rust 1.98.1·TypeScript 5.9.3·Dart 3.13.5의 공유 계약·API 빌드 및 픽스처 검사 통과 |
| `ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest` | 이전 `contracts-*` 태그가 없어 필드 삭제 자체 시험을 실행했다. 별도 합성 태그·탐침 잠금 회귀 3개 통과 |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | CI 검사기 시험 21개 통과 |

원장·어휘·검증 자료(변이 40개 포함)·설계 묶음·온톨로지 검사, Rust 형식·Clippy, 상대 링크와 변경 범위 검사도 통과했다.
