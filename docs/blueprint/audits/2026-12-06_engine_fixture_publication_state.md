# Audit 9 — 규칙 픽스처의 공개 상태

노드 `audit9-engine-fixture-only-not-surfaced` · 기준 커밋 `a432f9bd`.

- 두 DSL 버전과 두 로드 진입점에서 `fixture_only`에 릴리스 ID 문자열을 지정하면 `release_id` 오류를 반환한다. 키 생략과 `null`은 릴리스 미지정으로 처리한다. `candidate`·`released`에는 릴리스 ID와 근거 참조가 필요하다.
- 합성·실제 조항·온톨로지 검증용 `example_kind` 세 값은 `fixture_only`에만 허용한다. 오류는 `example_kind` 경로를 가리킨다.
- 새 평가 결과는 지급 판정과 관계없이 원래 규칙의 `publication_state`를 기록한다. 공유 계약은 이 필드가 있는 결과의 상태와 릴리스 ID 조합을 검사하고 이전 응답도 읽는다. 시나리오 어댑터의 합성 시험에서 중첩된 평가 결과의 `fixture_only`와 `release_id: null`을 확인한다. 계약 픽스처 `fixture-rule-001`의 릴리스 ID와 매니페스트의 픽스처 참조를 바로잡았다.
- 결과 형식 변경을 식별하도록 엔진 빌드를 `0.2.2+snapshot-json-1`로 올렸다. 입력 스냅샷 형식의 기존 골든 해시를 대조한다.

## 회귀 검증

수정 전 `cargo test -p onjeon-rules-engine --locked --offline --test loader_tightening --test loader_rejections --no-fail-fast`에서 픽스처의 릴리스 ID 수용, 검증 태그가 붙은 후보 규칙 수용, 결과의 공개 상태 누락을 각각 검출했다.

| 명령 | 관측 결과 |
|---|---|
| `ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline` | Rust 시험·문서 시험 573개 통과. 기존 픽스처 재생성 시험 1개 ignored. 두 DSL 버전·두 진입점의 로드 규칙, 세 공개 상태와 지급 판정 별 출력, 이전 응답의 왕복을 검증 |
| `bash packages/schemas/codegen/refresh_evidence.sh` | Rust 형식·Clippy, Rust·TypeScript·Dart 계약 빌드와 픽스처 검증, 스키마 Python 시험 158개 통과. 도구 Python 시험은 1,908개 중 1,902개 통과, 6개 건너뜀. [공유 계약 실행 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md) |
| `target/test-venv/bin/python -m unittest discover -s tools/daemon/runner_verify/tests -v` | 실행기 Python 시험 84개 통과 |
| `cargo test --manifest-path packages/rules-engine/order-tests/Cargo.toml --locked --offline --target-dir target/order-tests` | 해시의 객체 키 순서 독립성 2개 통과 |
| `cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline --target-dir target/scenario-api` | 4개 통과. 합성 규칙의 공개 상태와 비어 있는 규칙 릴리스 ID가 시나리오와 개인 평가의 JSON에 모두 표시된다 |
| `cargo test --manifest-path docs/blueprint/proposals/온톨로지/검증/runner/Cargo.toml --locked --offline` | 4개 통과. 원본 검증 규칙의 식별 정보 보존 확인 |
| `ontology_check.py`와 현재 온톨로지 실행기 | 질문 11/11, 제약 15/15, 릴리스·문서 모델 25/25, 금액 표시·비교 10/10 통과 |
| `python3 -I tools/blueprint_counts.py`, `python3 -I tools/ci/check_product_purpose.py`, `python3 -I tools/registry_check.py` | 생성 수치, 09의 정적 작업·증거 연결, 기관 원장 대조 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 41개 통과. Docker Compose를 사용할 수 없어 실기동 시험은 생략 |

P08·P14의 로컬 규칙 로딩·결과 직렬화 증거다. 실제 릴리스 상품의 경계일 계산과 화면에서 약관 원문 좌표까지의 추적은 [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)의 완료 조건을 따른다.
