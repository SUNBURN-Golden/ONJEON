# Audit 9 증거 원본과 로그 재생성

2차 수집 시작 시 HEAD는 `ba74a10200b8f20c3f2aefc09ef2fa8ba397b175`였다. 스키마 색인은 이 SHA와 작업 트리의 스키마 파일 해시, 전체 수집 로그 여섯 개의 묶음 해시를 담는다. `generic_checks.log`는 아홉 명령의 전체 출력을 수집했고, `refresh_evidence.sh --check`는 새로 수집한 여섯 로그를 게시본과 비교하고 색인의 해시를 확인한다. [공유 계약 색인](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

T-OP-00 시험은 정본 규칙을 포함한 소스 해시를 다시 계산하고 두 로그의 본문 전체를 대조한다. 모의 실행의 기대·실제와 별도 프로세스에서 실행한 319개 시험의 상세 출력을 각각 비교한다. unittest 수집은 재귀 호출을 일으킬 본문 대조 시험 하나를 제외하며, 본문 대조 시험은 전체 모음에서 실행된다. 같은 소스 해시의 머리말만 남긴 unittest 로그를 메모리에서 제공하면 이 시험이 실패한다. [모의 실행](../../daemon/reports/dry_run.log) · [unittest 실행](../../daemon/reports/unittest.log)

T-OP-09는 `--no-cli --no-userns`로 R1~R22를 실행해 PASS 14개, PARTIAL 7개, UNCONFIRMED 1개를 기록했다. 검사 366개 중 실패 0건, 미확인 17건, 명세 차이 2건이며 정적·로그 검사 13개가 통과했다. 실제 호스트의 보호 브랜치·단기 자격, 벤더 CLI와 R15의 가득 찬 디스크 분기는 이 수집에서 미확인이다. R6·R7·R9·R10의 실제 구성 목록에도 CLI와 시험 프록시가 빠져 있다. 시나리오 시험 모음은 기본 옵션으로 호스트가 지원하는 분기를 계속 실행한다. [실행 로그](../T-OP-09/audit9/runner_verify.log) · [정적 검사 로그](../T-OP-09/audit9/static_checks.log)

실행기 시험은 게시 JSON을 두 로그와 대조하고 실제 CLI 실행에서 다시 관측한 검사와 정적·로그 검사 전체를 비교한다. 시나리오 검사나 정적 검사를 모두 지운 뒤 JSON에서 두 로그를 다시 생성해도 재실행 비교에서 거부한다. 2026-10-16 기록은 당시 JSON에서 두 로그를 재생성하고, 별도 매니페스트의 게시 커밋 소스 해시와 각 파일 해시를 Git 이력에서 계산해 대조한다. 당시 실행 트리의 해시는 수집되지 않았다. [2026-10-16 보관본](../../../docs/vm_check/2026-10-16/runner_verify.json) · [게시 소스와 파일 해시](../T-OP-09/audit9/archive-2026-10-16.json)

1차 수정에서는 시간 초과가 발생한 소스 워크플로 시험의 Python 기록기를 Bash 함수로 바꿨다. 기존 버킷 입력과 두 OCR 모드에서 스크립트가 넘긴 인수를 NUL 구분으로 기록해 대조했다. 집중 시험과 가상 환경의 도구 시험 모음에서 모두 통과했다.

## 5차 수정

R9는 빌더의 하트비트 두 건을 기한 전에 처리하고 세 번째 봉투가 수신함에 들어간 뒤 강제 종료를 실행한다. 강제 종료 뒤 봉투 한 건의 수락 여부, 거부 사유, 반환 코드, 전이를 그대로 남긴다. 회귀 시험은 반환 코드를 `R-99`로 바꾸거나 관찰을 비운 다음 JSON에서 두 로그를 다시 만들고 재실행 비교가 실패하는지 검사한다. [실행 로그](../T-OP-09/audit9/runner_verify.log)

스키마 색인은 Git에서 확인한 수집 HEAD의 스키마 서브트리 ID와 실제 작업 트리 SHA-256을 기록하고, 두 값과 HEAD를 여섯 로그의 묶음 해시에 넣는다. 회귀 시험은 스키마 도입 전 루트 커밋과 다른 스키마 트리의 커밋을 거부한다. 로컬 Rust 설치 명령에 스키마 재실행에 필요한 rustfmt와 Clippy를 명시했다. [공유 계약 색인](../../../packages/schemas/codegen/evidence/EVIDENCE.md) · [로컬 시험 안내](../../../README.md#로컬-시험)

VM 도구 시험의 입력 해시에 `docs/BLUEPRINT.md`와 과거 검토 로그를 포함한 저장소 파일이 들어간다. 회귀 시험은 두 파일의 편집과 삭제가 해시를 바꾸고 새 도구 시험 로그의 게시 후에는 해시가 유지되는지 검사한다. [도구 시험 로그](../T-OP-09/audit9/unittest_tools_tests.log)

## 4차 수정

공통 검사 수집과 두 CI 작업은 Python 3.13.5 및 같은 Python 의존성 목록을 사용한다. CI 실행 이미지도 Ubuntu 24.04로 고정했다. 리디렉션 시험에서 잡은 `HTTPError`는 명시적으로 닫는다. 공통 검사 로그는 아홉 명령의 표준 출력과 표준 오류 전체를 담으며 재실행 비교에서 경과 시간만 치환한다. [공유 계약 증거](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

현재 VM 증거의 `unittest_tools_tests.log`는 `tools/tests` 전체를 상세 모드로 다시 실행한 기록이다. 수집 시작 HEAD와 검사 입력의 SHA-256을 기록한다. 실행기 시험은 소스 해시와 새로 실행한 unittest 본문을 대조한다. 시험 행을 삭제하고 해시와 요약을 유지한 로그도 거부한다. 2026-10-16의 같은 이름 파일은 당시 보고된 305개 시험 중 이름이 표시된 행 21개가 남은 발췌본으로 기록했다. [전체 unittest 로그](../T-OP-09/audit9/unittest_tools_tests.log) · [과거 발췌본 매니페스트](../T-OP-09/audit9/archive-2026-10-16.json)

실행기 시험 96개와 CI 연결 회귀 27개가 통과했다. 도구 시험 상세 로그에는 이름이 표시된 행 1,910개가 있으며 1,904개가 통과하고 6개를 건너뛰었다. VM과 공통 검사에서 독립적으로 수집한 도구 시험 본문 두 개가 경과 시간을 제외하고 일치했다. Compose 정책 시험은 40개 통과·1개 건너뜀이며 Docker가 없어 실기동 검사는 실행하지 못했다.

스키마 재생성 중 Python 시험 162개가 통과했다. 재실행한 아홉 명령의 공통 검사 로그는 게시할 본문과 일치했고, 시험 행을 지우고 묶음 해시를 다시 계산한 로그는 비교에서 실패했다. 경과 시간을 제외하고 나머지 다섯 로그도 이전 게시본과 일치했다. 게시 뒤 스키마·로그 묶음 해시를 포함한 읽기 전용 증거 시험 14개를 다시 실행했다. [스키마 색인](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

게시 후 `cargo test --all --locked --offline`에서 Rust 시험 574개가 통과하고 픽스처 재생성 시험 1개가 무시됐다. Cargo가 실행한 Python 코드 생성 모음은 160개 통과·2개 건너뜀이며 공통 검사 로그 재실행 대조를 포함한다.

## 3차 수정

실행기 재실행 비교는 고정된 입력에서 계산한 트리 OID를 보존한다. R14의 기대·실제 OID를 함께 바꾸고 JSON과 두 로그를 다시 만들어도 실제 재실행과의 비교에서 거부한다. 2026-10-16 보관 매니페스트는 실행기 JSON과 로그 다섯 개를 게시 커밋에 연결한다. 세 unittest 로그에서 머리말만 남긴 경우를 각각 거부한다. [재수집한 실행 로그](../T-OP-09/audit9/runner_verify.log) · [보관 매니페스트](../T-OP-09/audit9/archive-2026-10-16.json)

기본 스키마 시험은 아홉 공통 검사를 실행하고 경과 시간을 제외한 전체 출력을 `generic_checks.log`와 대조한다. Rust 시험 한 줄을 삭제하고 로그 묶음 SHA-256을 다시 계산하면 묶음 해시 검사는 통과하고 재실행 본문 비교는 실패한다. CI는 이 재실행에 필요한 boto3 가상 환경과 Cargo 캐시를 준비한다. [공유 계약 색인](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

수집 시작 시 HEAD는 `a2d2d8e2d9c4d9a37b9a285ed64c6a46bea89684`다. 기본 스키마 시험 162개, 실행기 시험 91개, CI 검사기 시험 21개가 통과했다. 공통 검사 로그는 기본 스키마 시험에서 다시 수집한 전체 본문과 일치했다. 도구 시험은 1,903개 통과·6개 건너뜀, Compose 정책 시험은 40개 통과·1개 건너뜀이다. 규칙 해시·시나리오 API·온톨로지 실행기 시험은 각각 2개·4개·4개가 통과했다. Docker와 ShellCheck가 필요한 Compose 통합 스모크는 실행하지 못했다.

`cargo test --all --locked --offline`에서 Rust 시험 574개가 통과하고 픽스처 재생성 시험 1개가 무시됐다. Cargo가 호출한 Python 모음에서도 스키마 시험 162개가 통과했다.

## 2차 실행 결과

| 검사 | 관측 결과 |
|---|---|
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 90개 통과. 현재 증거 재실행 비교, 검사 삭제 회귀, 보관본 출처 대조 포함 |
| T-OP-00 증거 시험 | 소스 해시와 두 본문이 재실행 결과와 일치. 머리말만 남긴 unittest 로그는 거부 |
| `target/test-venv/bin/python -m unittest discover -s tools/tests -v` | 1,903개 통과, 6개 건너뜀. 공유 계약의 공통 검사 로그에 전체 출력 수록 |
| `cargo test --all --locked --offline` | 작업 트리의 전용 빌드 디렉터리에서 574개 통과, 픽스처 재생성 시험 1개 무시. Rust에서 호출한 코드 생성 Python 시험 160개 통과 |
| `bash packages/schemas/codegen/refresh_evidence.sh --check` | 새로 수집한 로그 6개(3,504줄) 일치. 경과 시간만 치환했고 소스·로그 해시와 색인 시험 16개도 통과 |
| Rust 별도 작업공간 | 규칙 해시 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과 |
| CI 도구·Compose 정책 회귀 | CI 도구 21개, Compose 40개 통과. ShellCheck 시험 1개 건너뜀. Docker·ShellCheck가 필요한 통합 스모크는 미실행 |

## 1차 실행 결과

| 검사 | 관측 결과 |
|---|---|
| `cargo test --all --locked --offline` | 574개 통과, 픽스처 재생성 시험 1개 무시. Rust에서 호출한 코드 생성 Python 시험 160개도 통과 |
| Rust 별도 작업공간 | 규칙 해시 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과 |
| `target/test-venv/bin/python -m unittest discover -s tools/tests -v` | 1,903개 통과, 보관 자료·로컬 보관소·구형 botocore 전용 시험 6개 건너뜀 |
| `python3 -m unittest tools.tests.test_daemon_dry_run -v` | 320개 통과. 다시 실행한 로그는 경과 시간을 제외하고 보관 본문과 일치 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 87개 통과. 현재와 과거 보고서의 로그 대조 및 실행 도중 입력 변경 회귀 포함 |
| 공유 계약 빌드 | Rust·TypeScript·Dart 빌드 및 왕복 시험 통과. 이전 계약 태그가 없어 필드 삭제 자체 시험과 합성 태그 시험을 실행 |
| `bash packages/schemas/codegen/refresh_evidence.sh --check` | 작업 트리의 전용 Cargo 캐시에서 다시 수집한 로그 6개(총 3,504줄)가 경과 시간을 제외하고 모두 일치. 게시 색인의 스키마 해시와 로그 묶음 해시도 일치 |
| 설계·기타 검사 | Rust 형식·Clippy, 기관 원장, 검증 자료, 명세 검사(기계 47개·존재 72개), 온톨로지 제약, CI 도구 시험 21개 통과 |
| Compose 정책 회귀 | 40개 통과, ShellCheck 시험 1개 건너뜀. Docker·ShellCheck 환경이 필요한 통합 스모크는 미실행 |

첫 출시 완료는 실제 출시 경로의 데이터·계산·화면 증거를 사용하는 09 대응표에서 판정한다. [09 제품목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)
