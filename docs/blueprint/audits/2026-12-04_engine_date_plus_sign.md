# Audit 4 날짜의 선행 `+` 거부

대상 노드는 `audit4-engine-date-plus-sign`이다. 기준판의 `parse_date`는 정수 변환 전에 길이 10바이트, 고정 위치의 `-`, 연·월·일 각 자리의 ASCII 숫자를 확인한다. 이 검사는 Audit 2에서 도입됐다. [공통 날짜 파서](../../../packages/rules-engine/src/date.rs) · [Audit 2 수정 기록](2026-10-26_engine_parse_date_plus_sign.md).

회귀 시험에 감리 입력 `2026-+1-+1`과 월·일 중 한쪽에만 부호가 있는 `2026-+1-01`, `2026-01-+1`을 추가했다. `rule-0.1`과 `rule-0.2`에서 규칙 리터럴은 `eligibility.eq[1].date`의 로드 오류로, 평가 입력은 `event_date`의 `BadInput`으로 거부된다. JSON 텍스트 로더는 `+`를 `\u002b`로 이스케이프한 리터럴도 거부한다. 정상 날짜 `2026-01-01`은 지급액 1원의 합성 규칙을 평가할 수 있으며, JSON 재로드와 평가 결과에서 같은 규칙 내용 해시를 확인했다. [통합 시험](../../../packages/rules-engine/tests/date_format.rs).

## 로컬 검증

| 실행 | 결과 |
|---|---|
| `cargo test -p onjeon-rules-engine --locked --offline --lib --test date_format --no-fail-fast` | 단위 시험 17개·통합 시험 4개 통과. 지원 범위 109,573일 전체의 왕복 시험 포함 |
| 작업 트리 `target/` 안의 엔진 사본에서 ASCII 숫자 검사 세 줄을 제거한 뒤 `cargo test --offline --lib --test date_format --no-fail-fast` | 종료 코드 101. 공통 파서가 `2026-+1-+1`에 `Some(20454)`를 반환해 단위 시험 1개 실패. 규칙 리터럴 로드·평가 입력·JSON 텍스트 로드의 통합 시험 3개 실패. 정상 날짜 통합 시험 통과 |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | Rust 시험 570개 통과·실패 0개·기존 무시 1개. 내장 Python 시험은 39개 실행과 158개 실행(건너뜀 2개) 모두 성공 |
| 순서 보존 해시·시나리오 API·온톨로지 실행기의 별도 Cargo 시험 | 각각 2개·4개·4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,906개 실행·건너뜀 6개. 처음 지정한 `ONJEON_ONTOLOGY_RUNNER` 경로가 잘못되어 실행기 시험 모듈에서 파일 없음과 후속 인덱스 오류가 발생했다. 경로를 수정해 해당 모듈의 시험 15개를 모두 통과했다 |
| `tools/daemon/runner_verify/tests` 및 `infra/compose/tests`의 Python 시험 | 데몬 실행기 검증 84개 통과. Compose 정적 검사 41개 실행·건너뜀 1개 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings` | 모두 통과 |
| `check_product_purpose.py`, `spec_check.py` | 제품 목적 행 연결 검사와 명세 기계 검사 47/47·존재 검사 72/72 통과 |

이 기록은 합성 규칙을 사용한 엔진 회귀 증거다. P08의 실제 릴리스 상품 트윈 경계일 계산과 P14의 화면 숫자에서 약관 원문 좌표까지의 추적은 대응표에 명시된 완료 증거로 확인한다. [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
