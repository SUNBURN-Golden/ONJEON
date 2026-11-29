# Audit 8 개인 DB 로그 설정 정적 검사

기존 검사는 `db-private` 서비스 본문 전체에서 `log_min_messages=log`를 찾았다. Compose 설정을 메모리에 읽어 `-c`와 해당 설정 항목만 삭제하고 기존 YAML 주석을 남기자 기존 검사가 통과했다. 같은 입력을 수정된 검사에 넣자 `db-private command must set log_min_messages=log`로 실패했다. [Compose 설정](../../../infra/compose/docker-compose.yml) · [회귀 시험](../../../infra/compose/tests/test_compose_static.py)

수정된 검사는 YAML 주석을 건너뛰고 각 DB의 `command` 목록에서 PostgreSQL의 `-c 이름=값` 인수를 읽는다. 저장소에서 쓰는 블록 목록과 JSON 형식 인라인 배열은 Python 표준 라이브러리로 처리한다. 회귀 시험은 설정이 주석이나 다른 필드에만 있는 경우, 값이 다르거나 뒤에서 덮이는 경우, `-c`가 빠진 경우를 거부한다. 명령 목록에 붙은 주석과 인용된 문자열 안의 `#`도 검증한다.

| 실행 | 결과 |
|---|---|
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 43개 중 42개 통과. ShellCheck 미설치로 1개 건너뜀 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 단계 통과. Docker Compose 미설치로 실제 기동 단계 건너뜀 |
| `cargo test --all --locked --offline` | Rust 566개 통과, 1개 무시. 내장 Python 39개 통과. 코드 생성 시험 143개 중 141개 통과, 선택 시험 2개 건너뜀 |
| 별도 순서 시험·시나리오 API·온톨로지 실행기 `cargo test --locked --offline` | 각각 2개, 4개, 4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,828개 중 1,822개 통과, 선택 시험 6개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 81개 통과 |
| `python3 -I tools/ci/check_product_purpose.py`, `spec_check.py` | 제품 목적 추적과 설계 명세 정합성 검사 통과 |

이 실행의 증거 범위는 로컬 PostgreSQL 명령의 정적 검사다. 첫 출시 완료에는 대응표의 실제 데이터·트윈·화면 증거가 필요하다. [BLUEPRINT §8](../../../docs/BLUEPRINT.md#8-설계-불변식) · [09 제품 목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)
