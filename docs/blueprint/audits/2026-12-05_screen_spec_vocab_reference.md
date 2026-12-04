# Audit 1 화면·조작 설계서의 상태 어휘 참조 정정

2026-12-05 | `audit1-screen-spec-vocab-reference`

[BLUEPRINT §6](../../BLUEPRINT.md#6-공유-어휘-enum-레지스트리)은 화면·조작 설계서 §0과 §6 서두의 제3부 §44.3 참조(감사 지적 7·252행)를 [`packages/schemas/vocabulary.json`](../../../packages/schemas/vocabulary.json)으로 대체한다고 명시한다. §6.1에서 언급한 [`VOCABULARY.md`](../VOCABULARY.md)는 같은 JSON에서 생성한 어휘표다. [README의 문서 색인](../../../README.md#문서데이터개발-도구)에서 화면 상세 부록의 상태 어휘 기준을 BLUEPRINT §6으로 연결했다.

화면·조작 설계서 원문은 이번 노드의 허용 경로 밖에 있다. 두 과거 참조의 적용 기준은 상위 문서인 BLUEPRINT §6에서 정정했다. 이 기록은 문서 정합성에 대한 증거다. 제품 완료 판정에는 [09_제품목적_대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)의 P15·P19 실제 화면과 사용자 시험 증거를 적용한다.

## 검증

[회귀 시험](../../../tools/tests/test_screen_spec_vocab_reference.py)은 부록의 두 참조에 정본을 적용하는지, §6.1의 어휘표가 생성 문서임을 명시하는지, README에서 BLUEPRINT §6으로 이동할 수 있는지 확인한다. 기존 `tools/tests` 탐색 범위에 포함된다.

| 명령 | 실행 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p test_screen_spec_vocab_reference.py -v` | 변경 전 3개 시험 모두 실패, 변경 후 3개 모두 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,911개 실행, skip 6개, 실패 0 |
| `python3 tools/vocab_check.py --additive-since <작업 전 HEAD의 어휘 JSON>` | 고정 기준판과 작업 전 정본 대조 통과. 50개 축, 271개 값 |
| `bash packages/schemas/codegen/gen.sh --check` | 생성 파일 31개 최신 |
| `python3 -I tools/ci/check_product_purpose.py` | P01~P20 작업과 증거 담당 연결 및 필수 시험 ID 정합성 통과(정적 검사) |
| `cargo test --all --locked --offline` | Rust 570개 통과, 1개 ignored. 내장 Python 시험은 39개·158개 실행, skip 2개, 실패 0 |
| `cargo test --manifest-path packages/rules-engine/order-tests/Cargo.toml --locked --offline` | 2개 통과 |
| `cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline` | 4개 통과 |
| `cargo test --manifest-path docs/blueprint/proposals/온톨로지/검증/runner/Cargo.toml --locked --offline` | 4개 통과 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 41개 실행, skip 1개, 실패 0 |

변경 경로 4개가 허용 목록 안에 있음을 확인했다. `git diff --check`가 통과했고 원문 부록, 어휘 JSON과 생성 어휘표는 작업 전 HEAD와 일치했다.
