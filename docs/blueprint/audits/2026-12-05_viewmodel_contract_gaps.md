# Audit 9 뷰모델 계약 보완 검증

| 계약 | 회귀에서 대조한 동작 |
|---|---|
| `Amount` (I1) | `confirmed`는 0원을 포함한 정수 원과 출처를 함께 받는다. 나머지 상태에는 금액과 출처가 없어야 한다. `data_missing`인 줄·비교 셀·시나리오 설명에는 개별 금액을 `confirmed`로 표시해도 금액을 담을 수 없다. `DiffItem`에도 같은 금액 상태 규칙을 적용한다. |
| `ViewLine.refs` (I6) | 기존 스키마의 필수 키와 최소 길이 1을 확인했다. `confirmed` 줄의 누락·빈 배열을 스키마에서 거부하고, Rust 검사에서 구획의 범위를 벗어난 조항 쪽도 거부한다. |
| `DiffItem` (I6·I9) | 담보 판 `coverage_refs`와 근거 `refs`를 각각 한 개 이상 요구한다. 확인된 금액 차이와 금액 없는 새 제외를 같은 감소 묶음에서 왕복한다. 빈 목록·잘못된 담보 ID·근거 형식·구획 밖 조항 쪽을 거부하고, 15개 차이 유형과 4개 묶음의 대응을 시험한다. |
| `PlanView` 가격·예산 (I4) | 예산 값·최소·최대·간격, 현재 납입액과 가격 줄은 정수 원을 보존한다. 가격 `confirmed`에는 정수 원 후보 가격 한 개 또는 두 개, 가격 기준(`basis`)과 기준일을 요구한다. 다른 상태에는 미확인 사유를 요구하고 가격 값을 거부한다. JSON Schema와 TypeScript·Dart 디코더는 모든 가격 상태에서 `man`을 거부한다. |
| 공유 `Krw` 정밀도 | 9,007,199,254,740,990원과 9,007,199,254,740,991원이 서로 다른 값으로 왕복한다. 9,007,199,254,740,992원과 9,007,199,254,740,993원이 든 범위는 거부한다. |
| 시나리오 API 지급액 | 공개·개인 계산 진입점에서 9,007,199,254,740,991원은 그대로 반환한다. 9,007,199,254,740,992원은 `amount_out_krw_range` 계약 오류로 반환한다. |

만원 표시는 예산·현재 납입액에서 원을 10,000으로 나눈 값이다. 가격 줄의 `krw`에 두 값이 있으면 클라이언트는 전송 순서에 상관없이 최솟값과 최댓값을 계산한다. 두 끝에는 같은 단위 변환과 반올림을 적용한다. `krw: [21049]`와 `man: [0]`을 함께 보낸 가격 줄과 `krw: [21049, 21050]`에 역순 표시 값 `man: [2.1049, 2.1]`을 보낸 가격 줄을 거부한다. 원 단위 후보 값만 보낸 `[21049, 21050]`, `[21050, 21049]`의 표시 범위는 같다.

JSON Schema 문서 검증과 TypeScript·Dart 디코더는 상태별 필드, 배열 길이와 공유 `Krw`의 안전 정수 범위를 검사한다. Rust는 명시적 `null` 금액을 역직렬화 단계에서 거부하고, `checks::check_*`에서 교차 필드 관계, 근거 문법과 공유 `Krw` 범위를 검사한다. 세 언어는 같은 합성 픽스처를 왕복한다. [스키마 회귀](../../../packages/schemas/codegen/tests/test_schemas.py) · [Rust 회귀](../../../packages/schemas/src/view_model_tests.rs) · [빌드와 실행 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md).

호환성이 깨지는 필수 필드·조건·금액 범위 변경에 따라 전송 계약 버전을 0.1.0에서 0.2.0으로 올렸다. `Cargo.toml`의 `package.metadata.onjeon.contracts-version`을 생성 클라이언트, 오류·이벤트 검사와 태그 호환 검사에 사용한다. 비공개 Rust 크레이트의 `package.version`은 0.1.0이며, 이전 기준판에는 이 항목에 계약 버전도 기록돼 있었다. 작업 시작 커밋 `a432f9bd`의 `packages/schemas`를 `compat.py --prev`로 지정한 직접 비교에서 `PriceLine.man` 삭제를 포함한 호환성 단절 24건과 선택 필드 추가 1건을 확인했다. 버전 검사는 0.2.0에서 종료 코드 0을 반환했다. 기존 `contracts-*` 태그가 없는 이력에서는 별도로 태그 검사 자체 시험을 실행했다.

## 로컬 재실행

워크스페이스의 잠금 시험과 세 언어 빌드는 실제 작업 트리에서 커밋된 루트 `Cargo.lock`으로 실행했다. 시나리오 API도 커밋된 자체 잠금 파일을 사용했다.

| 명령 또는 도구 | 결과 |
|---|---|
| `cargo test -p onjeon-contracts --locked --offline view_model_tests` | 21개 통과. 가격 상태와 안전 정수 상한을 포함한다. |
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests -p test_schemas.py` | 42개 통과 |
| Python `jsonschema` Draft 2020-12 검사 | 스키마 14개와 픽스처 18개 검증. 모순된 표시 가격과 역순 표시 범위, 상한을 1원 넘긴 지급액을 거부했다. 정수 원만 담은 가격 후보 배열은 양쪽 순서를 허용했다. |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` | 생성물 31개와 Rust·TypeScript·Dart 계약 및 API 빌드·픽스처 검사 통과. TypeScript·Dart에서 미확인 0원, 빈 근거, 불완전한 가격 줄, `PriceLine.man`, 안전 정수 범위 밖 원을 거부했다. |
| 작업 공간 Rust 및 도구 Python 시험 | Rust 작업 공간 시험 통과. 도구 Python 시험 1,908개 중 1,902개 통과, 6개 건너뜀. |
| 별도 Rust 매니페스트 시험 | 시나리오 API 6개, 규칙 해시 순서 2개, 온톨로지 실행기 4개 통과 |
| `python -m unittest discover -s tools/daemon/runner_verify/tests -v` | 실행기 검증 84개 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | ShellCheck를 포함한 정적 시험 41개 통과. 이 환경에 Docker Compose가 없어 실제 기동 시험을 건너뛰었다. |

검증 범위는 합성 응답의 금액·참조·차이 항목이다. `python3 -I tools/release_readiness/check.py --json`은 종료 코드 1, 목적 행 20개와 기능 64개가 모두 open이라고 보고했다. 09의 P09·P10·P12·P14 완료 판정에는 실제 공시·계약 트윈의 차이 계산, 참여 담보와 약관 원문 연결, 실제 소비자 화면 관찰이 필요하다. [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
