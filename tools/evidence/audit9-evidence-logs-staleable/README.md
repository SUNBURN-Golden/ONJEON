# Audit 9 증거 원본과 로그 재생성

수집 시작 시 HEAD는 `78d4100353714948ff1f7463e51aa16d5703589c`였다. 스키마 색인은 이 SHA와 작업 트리의 스키마 파일 해시, 전체 수집 로그 여섯 개의 묶음 해시를 담는다. `generic_checks.log`는 아홉 명령의 전체 출력을 수집했고, `refresh_evidence.sh --check`는 새로 수집한 여섯 로그를 게시본과 비교하고 색인의 해시를 확인한다. [공유 계약 색인](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

T-OP-00은 정본 규칙을 포함한 소스 해시를 다시 계산하고, 전체 모의 실행의 기대·실제 행을 보관 본문과 비교한다. T-OP-09 보고서와 두 로그에는 선택한 규칙·과제와 실행기 소스의 SHA-256이 기록된다. 시험은 보고서에서 두 로그의 본문을 재생성해 대조한다. 2026-10-16 보관본도 당시 JSON과 대조했다. [T-OP-00 보고서](../../daemon/reports/dry_run.log) · [T-OP-09 로컬 검증](../T-OP-09/audit9/runner_verify.json) · [2026-10-16 보관본](../../../docs/vm_check/2026-10-16/runner_verify.json)

T-OP-09는 `--no-cli`로 R1~R22를 실행해 PASS 15개, PARTIAL 6개, UNCONFIRMED 1개를 기록했다. 검사 374개 중 실패는 0건이고 정적·로그 검사 13개가 통과했다. 1차 수정에서 새로 실행한 보고서도 소스 해시, 시나리오별 상태, 검사 집계와 정적 검사 결과가 보관본과 같았다. 실제 호스트의 보호 브랜치·단기 자격과 벤더 CLI는 이 로컬 실행에서 미확인이다. [실행 로그](../T-OP-09/audit9/runner_verify.log) · [정적 검사 로그](../T-OP-09/audit9/static_checks.log)

모의 실행과 실행기 로그 두 개의 마지막 줄을 하나씩 제거하자, 원래 해시 머리말이 있어도 본문 비교가 각각 실패했다. 실행기 시험에서 수집 도중 과제 파일을 바꾸자 도구가 종료 코드 1을 반환하고 기존 보고서를 보존했다. 공유 계약의 재생성 회귀 시험은 공통 검사 로그와 빌드 로그에서 한 줄씩 삭제하면 두 차이를 출력하고 종료 코드 1을 반환하는지 확인했다.

1차 수정에서는 시간 초과가 발생한 소스 워크플로 시험의 Python 기록기를 Bash 함수로 바꿨다. 기존 버킷 입력과 두 OCR 모드에서 스크립트가 넘긴 인수를 NUL 구분으로 기록해 대조했다. 집중 시험과 가상 환경의 도구 시험 모음에서 모두 통과했다.

## 실행 결과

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
