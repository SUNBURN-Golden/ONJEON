# Audit 9 공시 수집 전송 기한과 주소 검증

- 요청의 `timeout`을 단조 시계 기한으로 사용한다. DNS 조회 대기·연결·TLS·요청 쓰기·헤더와 본문 수신은 남은 시간으로 제한한다. DNS 대기 중 기한이 만료되면 요청을 종료해 호스트 예약을 해제한다. 실행 중인 시스템 DNS 호출은 반환될 때까지 데몬 스레드에 남으며, 프로세스당 동시 DNS 호출은 16개로 제한한다. 로컬 소켓 시험은 0.5초 기한으로 헤더·고정 길이 본문·청크 메타데이터에서 30ms 간격으로 한 바이트씩 보내는 응답을 중단하고 소켓이 닫히는지 확인한다. robots 응답이 기한을 넘기면 불완전한 규칙은 폐기하고 해당 호스트를 보류한다.
- robots 캐시는 호스트별로 갱신을 직렬화하며, 다른 호스트는 응답을 읽는 중에도 조회할 수 있다. 동시 시험에서 같은 출처의 중복 조회가 없고, 같은 호스트의 다른 포트와 스킴에도 동일한 보류가 적용되는 것을 확인했다.
- 설정과 환경 게이트를 모두 통과해야 DNS 조회를 할 수 있다. 루프백·사설·링크 로컬·공유 주소·멀티캐스트와 폐기된 6to4 릴레이 대역(`192.88.99.0/24`) 및 해당 비전역 IPv4 매핑은 TCP 소켓 생성 전에 거부한다. DNS 응답에 비전역 주소가 하나라도 있으면 요청을 거부한다. 허용된 주소로만 연결하며, HTTPS는 원래 호스트 이름을 HTTP Host와 TLS 서버 이름에 사용한다. 이 연결 경로는 로컬 서버와 TLS 호출 인자 검사로 검증했다. [IANA IPv4 특수 목적 주소 원장](https://www.iana.org/assignments/iana-ipv4-special-registry/iana-ipv4-special-registry.xhtml).

## 로컬 실행

전체 Python 시험은 `ONJEON_ONTOLOGY_RUNNER="$PWD/target/ontology/debug/ontology-case-runner"`와 `CARGO_NET_OFFLINE=true`로 실행했다.

| 실행 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p 'test_crawler*.py' -v` | 312개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,876개 실행, 1,870개 통과, 6개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `CARGO_TARGET_DIR="$PWD/target/audit9-round1/workspace" CARGO_NET_OFFLINE=true cargo test --all --locked --offline` | Rust 567개 통과, 1개 무시. 내장 Python 39개 통과, 코드 생성 시험 158개 실행 중 2개 건너뜀 |
| 잠금 파일을 사용한 순서 독립 해시·시나리오 API·온톨로지 실행기 Cargo 시험 | 각각 2개·4개·4개 통과 |
| 제품 목적 대응표·설계도 수치와 결정 색인·기관 원장·검증 표본 정합성 검사 | 통과 |
| `cargo fmt --all -- --check`와 `cargo clippy --locked --all-targets --offline -- -D warnings` | 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 41개 실행, 1개 건너뜀. Docker Compose 미설치로 실제 기동 시험 미실행 |

프로세스 안에서 소켓 수신 기한을 제거하거나, robots 잠금을 하나로 공유하게 하거나, 주소 검사를 제거했을 때 각 변경을 해당 회귀 시험이 검출했다.

검증 범위는 P02의 수집 도구 회귀다. 문서 종류별 확보율은 실제 공시 바이트 보존·구획 추출·판 연결의 증거로 산정한다. [제품 목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md).

## 수정 1차 공유 Cargo 빌드 진단

보고된 공유 `loader_tightening` 바이너리를 직접 실행해 깊이 제한, 전체 값 개수 제한, 두 식의 합산 제한 시험 실패를 재현했다. 공용 바이너리에는 `validate_json_size` 심볼이 없었고 이 작업 트리에서 새로 빌드한 바이너리에는 있었다. 작업 트리 전용 빌드에서 로더 시험 9개가 모두 통과했다. [바이너리 비교와 로더 재실행 기록](loader-cache.log).

현재 작업 트리의 `rule.rs` 수정 시각을 갱신해 이 경로에서 재검증할 때 Cargo가 해당 크레이트의 재빌드를 판단하도록 했다. 다른 작업 트리에서도 상속된 공용 경로를 덮어쓰도록 로컬 시험 절차에 `export CARGO_TARGET_DIR="$PWD/target/workspace"`를 추가했다. [로컬 시험 절차](../../../README.md#로컬-시험).

## 수정 2차 경로 가드 재검증

루트의 미추적 `target` 심볼릭 링크를 제거했다. 링크가 다시 생성되어 루트에는 Git이 무시하는 빈 `target/` 디렉터리를 뒀다. Cargo는 `tools/target/audit9-round2/` 아래의 작업 트리 전용 경로에서 오프라인으로 새로 빌드했다. `git status --porcelain=v1 --untracked-files=all`에 표시되는 경로는 모두 허용 범위에 있고 `target`은 표시되지 않았다. `git diff --check`도 통과했다.

- 수집기 회귀 시험 312개와 Rust 작업 공간 시험 567개가 통과했다. Rust 시험은 로더 회귀 9개를 포함하며 1개를 무시했다. 내장 Python 시험은 39개를 통과했고 코드 생성 시험은 158개 중 2개를 건너뛰었다.
- 전체 Python 시험은 1,876개 중 1,870개가 통과했고 6개를 건너뛰었다. 데몬 실행기 시험은 84개가 통과했다.
- 순서 독립 해시 2개, 시나리오 API 4개, 온톨로지 실행기 4개 및 CI 검사기 21개 시험이 통과했다. 포맷, Clippy, 제품 목적 대응표, 설계도 상태·수치, 기관 원장, 검증 표본과 설계 명세 검사도 통과했다.
- Compose 정적 시험은 41개 중 40개가 통과했고 ShellCheck 시험 1개를 건너뛰었다. Docker Compose가 설치되어 있지 않아 실제 기동 시험은 실행하지 않았다.

## 수정 3차 경로 가드 재검증

작업 트리 루트의 미추적 `target` 심볼릭 링크를 제거했다. 작업 공간의 캐시 관리 프로세스가 유휴 작업 트리에 이 링크를 다시 만들기 때문에 검증 중에는 Git이 무시하는 빈 `target/` 디렉터리를 뒀다. 새 Cargo 빌드와 시험 로그는 `tools/target/audit9-round3/`에 뒀다. 빌드에는 오프라인 모드를 사용했고, Python 전체 시험은 이 경로에서 새로 빌드한 온톨로지 실행기를 사용했다.

- Git이 보고하는 추적·미추적 변경 경로 8개를 `paths_within_scope`로 검사해 모두 허용 범위임을 확인했다. 동일한 목록에 `target`을 추가하면 검사가 거부했다. `git diff --check`도 통과했다.
- 수집기 312개와 Rust 작업 공간 567개가 통과했다. Rust 시험은 `loader_tightening` 9개를 포함했고 1개를 무시했다. 내장 Python 시험 39개가 통과했고 코드 생성 시험은 158개 중 2개를 건너뛰었다.
- 전체 Python 시험은 1,876개 중 1,870개가 통과했고 6개를 건너뛰었다. 데몬 실행기 시험 84개가 통과했다.
- 순서 독립 해시 2개, 시나리오 API 4개, 온톨로지 실행기 4개, CI 검사기 21개가 통과했다. 포맷, Clippy, 기관 원장, 검증 표본, 구현 수치와 설계 명세 검사도 통과했다.
- Compose 정적 시험은 41개 중 40개가 통과했다. ShellCheck 부재로 1개를 건너뛰었고 Docker Compose 부재로 실제 기동 시험을 생략했다.

## 수정 4차 DNS 기한과 주소 필터 재검증

- 수정 전 테스트에서 `192.88.99.2`가 소켓 생성까지 진행하고, 지연된 robots DNS 조회에서 호출자가 기한 이후에도 대기하는 것을 재현했다. 수정 후에는 해당 IPv4 주소, IPv4 매핑 주소, 전역 주소와 폐기된 릴레이 주소가 섞인 응답을 모두 소켓 생성 전에 거부했다.
- `max_global_hosts=1`과 robots 기한 0.1초로 시험했다. 첫 호스트의 DNS 호출을 계속 대기시킨 상태에서 첫 요청이 종료됐고, 두 번째 호스트가 같은 크롤러의 호스트 예약으로 robots와 페이지를 받아 왔다. 이 회귀 시험은 별도 프로세스에서 10회 반복해 모두 통과했다. 별도 시험에서 DNS 작업 슬롯이 가득 차면 새 조회가 기한 내에 종료되고, 늦은 조회가 반환된 뒤 작업 슬롯이 다시 사용 가능한 것을 확인했다.

빌드와 로그는 작업 트리의 `target/audit9-round4/`에 뒀다. Rust는 1.98.1을 사용했고 Cargo 시험은 잠금 파일과 오프라인 모드로 실행했다.

| 실행 | 결과 |
|---|---|
| 수집기 Python 시험 | 314개 통과. 루프백 소켓 시험 5개 포함 |
| 전체 Python 시험 | 1,878개 실행, 1,872개 통과, 6개 건너뜀 |
| 데몬 실행기·CI 검사기 Python 시험 | 각각 84개·21개 통과 |
| Rust 작업 공간 및 순서 독립 해시·시나리오 API·온톨로지 실행기 | 각각 567개·2개·4개·4개 통과. 작업 공간 시험 1개 무시. 내장 Python 시험 39개 통과, 코드 생성 시험 158개 중 2개 건너뜀 |
| Rust·TypeScript·Dart 계약 빌드와 호환 시험 | 세 언어 빌드와 호환 시험 3개 통과. 이력에 출시 태그가 없어 `--latest`는 자체 시험을 실행했고, 별도 시험은 임시 태그로 세 언어의 호환 결과를 확인했다 |
| 포맷·Clippy·설계도·어휘·기관 원장·검증 표본·설계 명세·변경 경로 검사 | 통과 |
| Compose 정적 시험 | ShellCheck 포함 41개 통과. Docker Compose 부재로 실제 기동 시험 생략 |

## 수정 5차 Python 버전 간 주소 정책과 본문 종료 재검증

- CPython 3.12.3에서 기존 주소 검사로 `192.0.0.8`과 해당 IPv4 매핑 주소가 TCP 소켓 생성까지 진행하는 것을 재현했다. 수집기는 IANA 주소 대역을 코드에 두고 `ipaddress`는 주소 구문 분석과 대역 소속 확인에 사용한다. 수정 후 두 주소와 이를 포함한 혼합 DNS 응답은 소켓 생성 전에 거부됐고, `192.0.0.9`·`192.0.0.10`과 `2001::/23`의 전역 IPv6 배정 주소는 해석된 주소로 연결을 시도했다. [IPv4 특수 목적 주소](https://www.iana.org/assignments/iana-ipv4-special-registry/iana-ipv4-special-registry.xhtml) · [IPv6 특수 목적 주소](https://www.iana.org/assignments/iana-ipv6-special-registry/iana-ipv6-special-registry.xhtml) · [IPv6 전역 유니캐스트 주소](https://www.iana.org/assignments/ipv6-unicast-address-assignments/ipv6-unicast-address-assignments.xhtml).
- 수정 전 고정 길이 PDF와 청크 인코딩 PDF를 실제 `HTTPResponse`로 읽고, 본문 수신 완료 후 소비 중에 가짜 시계를 기한 너머로 이동하면 검증기가 `STREAM_ERROR`를 반환했다. 수정 후 두 경우 모두 추가 읽기 없이 정상 종료해 문서 검증을 통과했다. 본문 바이트·청크 종료 표식·연결 종료가 아직 남아 있거나 마지막 읽기가 기한을 넘기면 여전히 타임아웃이 발생한다.

빌드와 로그는 작업 트리의 `tools/tests/target/audit9-round5/`에 뒀다. Rust 1.98.1로 잠금 파일과 오프라인 모드를 사용했다.
첫 Python 실행에서는 작업 트리 안의 `TMPDIR`을 지정해 온톨로지 임시 파일 격리 시험 3개가 실패했다. 기본 임시 경로를 복원한 뒤 해당 회귀 시험과 Python 전체 시험을 다시 실행해 통과했다.

| 실행 | 결과 |
|---|---|
| 수집기 Python 시험 | CPython 3.12.3과 3.13.5에서 각각 319개 통과. 각 실행에 루프백 소켓 시험 5개 포함 |
| 전체 Python 시험 | 1,883개 실행, 1,877개 통과, 6개 건너뜀 |
| 데몬 실행기·CI 검사기 Python 시험 | 각각 84개·21개 통과 |
| Rust 작업 공간 및 순서 독립 해시·시나리오 API·온톨로지 실행기 | 각각 567개·2개·4개·4개 통과. 작업 공간 시험 1개 무시. 내장 Python 시험 39개 통과, 코드 생성 시험 158개 중 2개 건너뜀 |
| Rust·TypeScript·Dart 계약 빌드와 호환 시험 | 세 언어 빌드와 호환 시험 3개 통과. 출시 태그 조회에서는 쓰일 태그가 없어 자체 시험을 실행했다 |
| 포맷·Clippy·어휘·기관 원장·검증 표본·설계도·설계 명세·데몬 모의 실행·경로 검사 | 통과 |
| Compose 정적 시험 | ShellCheck 포함 41개 통과. Docker Compose 부재로 실제 기동 시험 생략 |
