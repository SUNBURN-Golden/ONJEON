# Audit 9 — 출처 변경 감지에서 차단·중단 안내 제외

`audit9-detect-soft-block-saved-as-changed`의 시작 커밋 `f491c2e`는 이미 HTTP 200의 MIME과 PDF·HTML 시그니처를 `samples.csv`의 `format`과 대조했다. HTML 표본을 조회할 때 일부 해외 접속 제한·서비스 중단 안내도 이 형식 검사를 통과했다. HTTP 200으로 반환된 해외 접속 차단 3건과 감독당국 서비스 중단 3건이 조사에 남아 있다. [2026-10-09 접근 기록](../../../data/registry/access_log.csv).

`detect`는 기존 HTML 응답 검사에 한국어·영어 해외 접속 제한 및 서비스 중단 문구를 추가했다. 앞 64 KiB의 태그·엔티티·공백을 처리해 문구를 검사하며, 검사 경계에서 잘린 멀티바이트 문자는 디코더가 보류한다. 서비스 중단 문구는 페이지 제목(`title`)과 최상위 제목(`h1`)에서 찾고 링크와 탐색 메뉴·바닥글의 공지는 제외한다. 거부된 응답은 `fetch_failed`, `block_page` 사유, 기준 해시와 최종 응답 URL을 남기고 종료 코드 1을 낸다. 현재 해시 비교·다운로드 캐시·RawAsset·성공 관측은 응답 검사를 통과한 뒤에만 진행한다.

## 회귀 증거

| 입력 | 루프백 HTTPS 서버 및 로컬 보관소에서 확인한 결과 |
|---|---|
| HTTP 200 `text/html`, CP949 해외 IP 제한 안내 및 UTF-8 서비스 일시 중단 안내 | 동일한 시험에서 수정 전 두 응답 모두 `changed`·종료 0. 수정 후 `fetch_failed`·종료 1. 보고서에 현재 해시·보관 키·관측 키가 없고 기존 캐시·보관 파일의 목록과 바이트가 일치한다 |
| HTML 차단·중단 안내와 같은 바이트 해시가 기준값에 기록된 경우 | `fetch_failed`·종료 1. 기준 해시만 기록하고 다운로드 파일과 새 보관 객체·관측을 만들지 않는다 |
| PDF 표본에 HTML MIME 또는 PDF MIME으로 위장한 HTML 응답 | 각각 `content_type_mismatch` 또는 `wrong_signature`로 실패하고 보관 경로에 쓰지 않는다 |
| 정상 HTML의 공시 표 값 변경 | `changed`·종료 0. 실제 캐시·원본 객체의 바이트가 응답과 일치하고 관측 JSON에 `changed`가 기록된다 |

모의 응답 시험에는 영어 지역 제한·점검 문구, EUC-KR 점검 안내, 일반 로그인 링크와 해외 보장 조건 또는 해외 IP 제한이 없다는 문구가 들어 있는 정상 HTML, 안내 문구가 들어 있는 PDF도 포함한다. [회귀 시험](../../../tools/tests/test_verify_sources_fetch.py).

## Fix round 1 재실행

보고된 스키마 증거 실패의 경로는 `audit9-i7-store-vs-reject`였다. 이 작업 트리에서는 `tree_hash.sh` 결과 `dca6c83cb2cd33708832020ba5eeff20e5cb1963efda0ad68a77debea4caf93d`가 [증거 색인](../../../packages/schemas/codegen/evidence/EVIDENCE.md)과 일치했다. `test_evidence.py`의 15건이 통과했다.

| 실행 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p 'test_verify_sources*.py' -v` | 73건 통과, 비공개 보관본 재현 3건 건너뜀 |
| `python3 -m unittest discover -s tools/tests -v` | 1,861건 통과, 비공개 보관본 5건과 구버전 botocore 시험 1건 건너뜀 |
| `cargo test --all --locked --offline` | 567건 통과, 1건 무시. `python_codegen_suite_passes` 통과, 내부 코드 생성 시험 156건 통과·2건 건너뜀 |
| 별도 Cargo 작업 공간 시험 | 규칙 해시 순서 2건, 시나리오 API 4건, 온톨로지 실행기 4건 통과 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --all-targets -- -D warnings` | 모두 통과 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84건 통과 |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | 21건 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 40건 통과, ShellCheck 시험 1건과 Docker Compose 기동 시험 건너뜀 |
| 기관 원장·어휘·검증 자료·설계도 수치·diff 검사 | 통과, 검증 자료 검사기가 변조 40종을 탐지 |

## Fix round 2 재실행

두 임시 Cargo 작업 공간으로 같은 `CARGO_TARGET_DIR`를 공유하는 상황을 재현했다. 첫 작업 공간에서 빌드한 시험 실행 파일을 두 번째에서 재사용할 때 `env!("CARGO_MANIFEST_DIR")`는 첫 작업 공간의 경로를 반환했다. 보고된 스키마 실패가 다른 작업 트리의 Python 시험을 실행한 경로와 일치한다.

이 작업 트리를 로컬 `origin/main`의 `ea7a758`로 fast-forward했다. 이 기준판에는 Cargo가 시험을 시작한 패키지 디렉터리에서 코드 생성 시험을 찾도록 하는 [수정과 회귀 시험](../../../packages/schemas/src/tests.rs), 그리고 갱신된 [스키마 증거](../../../packages/schemas/codegen/evidence/EVIDENCE.md)가 포함된다. `tree_hash.sh`의 `6a2172bbcadd81a89b5f14e7908c9fb7c18e8a8d03390a6d355429676da31586`가 증거 색인과 일치했고 `test_evidence.py` 15건이 통과했다.

기준판의 검증 도구로 루프백 회귀를 다시 실행했다. 해외 IP 제한과 서비스 중단 응답 모두 다른 기준 해시에서는 `changed`, 같은 기준 해시에서는 `unchanged_bytes`를 반환해 네 하위 시험이 실패했다. 수정된 도구는 네 경우 모두 `fetch_failed`를 반환했다. 출처 검증 시험 전체는 73건 통과, 비공개 보관본 시험 3건 건너뜀이다.

| 실행 | 결과 |
|---|---|
| 작업 트리 전용 Cargo 대상으로 `cargo test --all --locked --offline` | 568건 통과, 1건 무시. `python_codegen_suite_passes`와 런타임 패키지 경로 회귀가 모두 통과했다. 내부 코드 생성 모음은 156건 통과, TypeScript·Dart가 필요한 선택 시험 2건 건너뜀 |
| `python3 -m unittest discover -s tools/tests -v` | 1,899건 통과, 비공개 보관본 5건과 구버전 botocore 시험 1건 건너뜀 |
| 별도 Cargo 작업 공간 시험 | 규칙 해시 순서 2건, 시나리오 API 4건, 온톨로지 실행기 4건 통과 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings` | 모두 통과 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84건 통과 |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | 21건 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 40건 통과, ShellCheck 시험 1건과 Docker Compose 기동 시험 건너뜀 |
| 기관 원장·어휘·검증 자료·설계도 수치·설계 묶음·diff 검사 | 모두 통과 |

문구 검사는 앞 64 KiB의 알려진 신호를 대상으로 한다. 증거는 합성 응답과 로컬 보관소 실행에서 얻었다. [제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md) P02의 실제 원문 확보·판 연결과 P03의 R2 관측 대조·변경 재처리 증거는 각 행의 완료 기준을 따른다.

## Fix round 3 재실행

`c886560`에서 루프백 회귀를 실행해 두 실패를 재현했다. 차단 문구 뒤의 CP949 글자가 64 KiB 경계에서 잘리면 `changed`·종료 0이었다. 표 값이 바뀐 공시 HTML에 `시스템 점검 안내` 바닥글 링크를 추가하면 `fetch_failed`·종료 1이었다.

수정 후 `--archive-new`를 켠 같은 시험에서 CP949 차단 페이지는 `fetch_failed`·종료 1로 기록됐다. 미리 넣어 둔 캐시와 보관 파일의 목록·바이트가 일치했고 결과에 현재 해시·원본 키·관측 키가 없었다. 바닥글 링크가 있는 공시는 `changed`·종료 0으로 기록됐다. 캐시와 RawAsset은 응답 바이트와 일치했고 관측 JSON에도 `changed`가 기록됐다. 제목의 실제 중단 안내와 일반 본문·링크의 점검 안내도 각각 시험했다. [회귀 시험](../../../tools/tests/test_verify_sources_fetch.py).

첫 Rust 작업 공간 실행에서 스키마 호환성 프로브가 상속한 공유 Cargo 대상 경로의 증분 빌드 파일을 찾지 못했다. `CARGO_TARGET_DIR`를 이 작업 트리의 경로로 지정하고 같은 명령을 다시 실행해 스키마 호환성 시험을 포함한 작업 공간 시험이 통과했다.

온톨로지 임시 파일 시험은 변이 파일이 저장소 밖에 생기는지 확인한다. Python 전체 시험 재실행에는 OS 기본 임시 디렉터리를 사용했다.

| 실행 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p 'test_verify_sources*.py' -v` | 74건 통과, 비공개 보관본 재현 3건 건너뜀 |
| `python3 -m unittest discover -s tools/tests -v` | 1,900건 통과, 비공개 보관본 시험 5건과 구버전 botocore 시험 1건 건너뜀 |
| `cargo test --all --locked --offline` | 568건 통과, 1건 무시. 내부 코드 생성 시험 156건 통과, TypeScript·Dart 선택 시험 2건 건너뜀 |
| 별도 Cargo 작업 공간 시험 | 규칙 해시 순서 2건, 시나리오 API 4건, 온톨로지 실행기 4건 통과 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings` | 모두 통과 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84건 통과 |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | 21건 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 40건 통과, ShellCheck 시험 1건과 Docker Compose 기동 시험 건너뜀 |
| 기관 원장·어휘·검증 자료·설계도 수치·설계 묶음·온톨로지 검사 | 모두 통과 |
