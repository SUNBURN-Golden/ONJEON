# Audit 8 개인 DB 로그 설정 정적 검사

## 최초 수정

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

## 재검토 1차

검사는 `-c` 설정 이름을 소문자로 바꾸고 하이픈을 밑줄로 바꾼 뒤, 명령에 나온 순서대로 값을 기록한다. 같은 설정의 마지막 값으로 개인 DB 로그 정책을 검증한다. [PostgreSQL 16 설정 이름](https://www.postgresql.org/docs/16/config-setting.html#CONFIG-SETTING-NAMES-VALUES) · [PostgreSQL 명령 인수 처리](https://doxygen.postgresql.org/guc_8c_source.html#l06243)

정규화를 추가하기 전에는 회귀 시험에서 `-c LOG_MIN_MESSAGES=warning`과 `-c log-min-messages=warning`을 뒤에 붙인 두 입력이 모두 검사를 통과해 실패했다. 수정 후에는 두 입력과 소문자·밑줄 표기의 `warning` 덮어쓰기를 모두 거부하고, 각 입력의 끝에 `-c log_min_messages=log`를 다시 붙이면 통과한다. 실제 Compose 설정에서 기존 YAML 주석을 남긴 채 `-c log_min_messages=log`만 지운 입력도 다시 거부했다. [회귀 시험](../../../infra/compose/tests/test_compose_static.py)

| 재실행 | 결과 |
|---|---|
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 44개 중 43개 통과. ShellCheck 미설치로 1개 건너뜀 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 단계 통과. Docker Compose 미설치로 실제 기동 단계 건너뜀 |
| `cargo test --all --locked --offline` | Rust 566개 통과, 1개 무시. 내장 Python 39개 통과. 코드 생성 시험 145개 중 143개 통과, 선택 시험 2개 건너뜀 |
| 별도 순서 시험·시나리오 API·온톨로지 실행기 `cargo test --locked --offline` | 각각 2개, 4개, 4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,828개 중 1,822개 통과, 선택 시험 6개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 81개 통과 |
| `python3 -I tools/ci/check_product_purpose.py`, `spec_check.py` | 제품 목적 추적과 설계 명세 정합성 검사 통과 |

## 재검토 2차

`db-private.command`에 `-c`와 큰따옴표 또는 작은따옴표로 감싼 `log_min_messages=warning`을 메모리에서 추가했다. PyYAML로 읽은 마지막 인수는 두 경우 모두 `log_min_messages=warning`이었고, 수정 전 정적 검사는 두 입력을 통과시켰다. JSON 호환 유니코드 이스케이프로 밑줄을 적은 입력에서도 같은 실패를 재현했다. [PostgreSQL 16 서버 로그 등급](https://www.postgresql.org/docs/16/runtime-config-logging.html#GUC-LOG-MIN-MESSAGES)

검사는 한 줄짜리 블록 항목의 작은따옴표와 JSON 호환 큰따옴표 문자열을 해석해 설정 이름과 값을 추출한다. 문자열 안의 `#`를 보존하고 `''`는 작은따옴표 한 개로 해석하며 항목 뒤에 붙은 주석은 건너뛴다. 지원 범위는 이 블록 목록과 인라인 JSON 배열이다. YAML 태그가 붙은 설정은 검사를 실패시킨다. 세 덮어쓰기 입력은 수정 후 모두 거부됐고 마지막에 `-c log_min_messages=log`를 다시 붙이자 모두 통과했다. 실제 설정을 지우고 기존 주석만 남긴 경우도 다시 거부했다. [회귀 시험](../../../infra/compose/tests/test_compose_static.py)

| 재실행 | 결과 |
|---|---|
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 46개 중 45개 통과. ShellCheck 미설치로 1개 건너뜀 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 단계 통과. Docker Compose 미설치로 실제 기동 단계 건너뜀 |
| `cargo test --all --locked --offline` | Rust 566개 통과, 1개 무시. 내장 Python 39개 통과. 코드 생성 시험 145개 중 143개 통과, 선택 시험 2개 건너뜀 |
| 별도 순서 시험·시나리오 API·온톨로지 실행기 `cargo test --locked --offline` | 각각 2개, 4개, 4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,828개 중 1,822개 통과, 선택 시험 6개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 81개 통과 |
| `python3 -I tools/ci/check_product_purpose.py`, `spec_check.py` | 제품 목적 추적과 설계 명세 정합성 검사 통과 |

## 재검토 3차

기존 명령 목록을 `db-private.x-command-example`의 여러 줄 문자열에 복사하고 실제 `db-private.command`에는 `log_min_messages=warning`을 설정했다. PyYAML의 `SafeLoader`와 `CSafeLoader`는 모두 실제 명령에서 `warning`을 읽었지만 이전 정적 검사는 이 입력을 통과시켰다. [Compose 확장 필드](https://docs.docker.com/reference/compose-file/extension/) · [회귀 시험](../../../infra/compose/tests/test_compose_static.py)

수정된 검사는 PyYAML로 Compose 파일 전체를 읽고 `services.db-private.command`의 목록에서 PostgreSQL의 `-c 이름=값` 인수를 확인한다. 저장소의 Compose 파일은 통과했고, 확장 필드에만 올바른 설정을 둔 입력과 기존 주석만 남긴 입력은 모두 `db-private command must set log_min_messages=log`로 실패했다. CI의 두 Compose 시험 단계는 각각 가상 환경에 시험 의존성을 설치한다. [CI 설정](../../../.github/workflows/ci.yml)

| 재실행 | 결과 |
|---|---|
| `target/compose-venv/bin/python -I -m unittest discover -s infra/compose/tests -v` | ShellCheck 포함 46개 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 가상 환경에서 정적 시험 46개 통과. Docker Compose가 없어 실제 기동 단계 건너뜀 |
| `ci.yml`의 `compose-smoke` 및 `rules-engine` Compose 시험 단계 로컬 재실행 | 별도 가상 환경 두 곳에서 각각 정적 시험 46개 통과. 기동 단계는 위와 같이 건너뜀 |
| `cargo test --all --locked --offline` | Rust 566개 통과, 1개 무시. 내장 Python 39개 통과. 코드 생성 시험 143개 중 141개 통과, 선택 시험 2개 건너뜀 |
| 별도 순서 시험·시나리오 API·온톨로지 실행기 `cargo test --locked --offline` | 각각 2개, 4개, 4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 시스템 기본 임시 디렉터리로 재실행. 1,828개 중 1,822개 통과, 선택 시험 6개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 81개 통과 |
| 워크플로 정책·비밀 경로·제품 목적·설계 명세 검사 | 모두 통과 |

첫 도구 시험 실행에서 작업 트리 아래로 `TMPDIR`를 지정하자 임시 파일이 저장소 밖에 있어야 한다는 온톨로지 시험 3개가 실패했다. 시스템 기본 임시 디렉터리에서 세 시험과 전체 도구 시험을 다시 실행해 통과를 확인했다.

## 재검토 4차

`main`과의 병합에서 `compose-smoke` 단계는 ShellCheck 확인, PyYAML 가상 환경 설치, 정적·실기동 시험을 모두 유지했다. 두 건너뜀 설정은 `0`이며 `smoke.sh`는 가상 환경의 Python을 사용한다. `rules-engine`의 별도 Compose 정적 시험도 가상 환경에서 실행한다. 워크플로 회귀 시험은 가상 환경을 뺀 `main` 단계, 실기동 건너뜀, ShellCheck 누락, 가상 환경 밖에서의 정적 시험 실행을 각각 거부했다. [CI 설정](../../../.github/workflows/ci.yml) · [워크플로 회귀 시험](../../tests/test_ci_workflow.py)

실제 Compose 설정에서 `-c log_min_messages=log`만 지우고 기존 주석을 남겼다. 기존 문자열 검사는 통과했고, YAML의 실제 명령을 읽는 검사는 `db-private command must set log_min_messages=log`로 실패했다. 원본 설정은 통과했다. [Compose 회귀 시험](../../../infra/compose/tests/test_compose_static.py)

| 재실행 | 결과 |
|---|---|
| `ci.yml`의 두 Compose 시험 단계 | 별도 가상 환경에서 ShellCheck를 포함한 정적 시험 각 46개 통과. 격리된 Docker 26.1.5 및 Compose 2.26.1에서 개인 DB 로그, 양방향 네트워크 격리, 객체 권한, 시험 자원 정리를 확인했다. `LIVE: PASSED`, 종료 코드 0. |
| 도구 및 실행기 Python 전체 시험 | 도구 시험 1,835개 중 1,829개 통과, 기존 선택 시험 6개 건너뜀. 실행기 시험 81개와 CI 검사기 시험 21개 통과. |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | rule-0.2 효과 왕복을 포함한 Rust 시험·문서 시험 566개 통과, 기존 재생성 시험 1개 ignored. 별도 순서·시나리오 API·온톨로지 실행기 시험 각각 2개, 4개, 4개 통과. |
| 계약 빌드 및 호환 검사 | Rust·TypeScript·Dart 빌드, 이전 태그 부재 시 필드 삭제 자체 시험, 합성 태그와 잠금 회귀를 포함한 코드 생성 Python 시험 145개 통과. |
| 추가 검사 | Rust 형식·Clippy, 워크플로 권한과 액션 고정, 추적 파일, 기관 원장, 어휘, 출처 검증 자료와 변이 40개, BLUEPRINT 수치, 제품 목적, 설계 명세 및 데몬 필수 dry run 통과. |

## 재검토 5차

README대로 `target/compose-venv`에 PyYAML을 설치한 뒤 일반 셸에서 갱신 명령을 실행했다. 수정 전에는 시스템 Python이 정적 시험을 실행해 `ModuleNotFoundError: No module named 'yaml'`로 종료했다. `smoke.sh`는 이제 자기 위치를 기준으로 작업 트리의 가상 환경을 먼저 선택하고, 그 Python을 실행할 수 없으면 `PATH`의 `python3`을 사용한다. [설정 절차](../../../infra/compose/README.md#시험) · [스모크 스크립트](../../../infra/compose/smoke.sh)

새 회귀 시험은 공백이 있는 작업 트리 경로를 만들고 다른 디렉터리에서 스크립트를 실행한다. 가상 환경이 없을 때 `PATH`의 Python을, 두 실행 파일이 모두 있을 때 작업 트리의 Python을 선택해야 통과한다. 수정 전에는 두 번째 경우가 실패했다. 실제 Compose 설정에서 명령 인수만 지우고 주석을 남긴 변이도 다시 거부했고 원본 설정은 통과했다. [회귀 시험](../../../infra/compose/tests/test_compose_static.py)

README의 가상 환경을 설치한 뒤 `PATH`에 추가하지 않고 두 명령을 실행했다. 실기동 시험에는 격리된 Linux Docker 26.1.5와 Compose 2.26.1을 사용했다.

| 재실행 | 결과 |
|---|---|
| T-OP-01의 `bash infra/compose/smoke.sh` | ShellCheck 포함 정적 시험 47개 통과. 실기동과 시험 자원 정리 확인. `LIVE: PASSED`, 종료 코드 0. |
| `ONJEON_SMOKE_LEGACY_PORT=18334 bash infra/compose/smoke.sh` | 정적 시험 47개 통과. 갱신 뒤 공개 객체 저장소 포트 18334 유지 및 시험 자원 정리 확인. `LIVE: PASSED`, 종료 코드 0. |
| 가상 환경이 없는 복사본에서 `PATH`에 CI용 가상 환경을 지정한 스모크 실행 및 `rules-engine`의 Compose 시험 단계 | 각각 정적 시험 47개 통과. |
| 도구 및 실행기 Python 시험 | 도구 시험 1,835개 중 1,829개 통과, 기존 선택 시험 6개 건너뜀. 실행기 시험 81개 통과. |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` 및 별도 Cargo 시험 | 작업 공간 Rust 시험·문서 시험 566개 통과, 기존 재생성 시험 1개 무시. 별도 순서·시나리오 API·온톨로지 실행기 시험 각각 2개, 4개, 4개 통과. |
| 추가 검사 | 코드 생성 Python 시험 145개, 세 언어의 계약 빌드와 태그 호환 자체 시험, Rust 형식·Clippy, 워크플로 및 설계 명세 검사 통과. |
