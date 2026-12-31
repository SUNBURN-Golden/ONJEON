# Audit 9 과제 시험 경로 검증

노드 `audit9-plan-task-path-defects` · 재현 기준 `c2fcd3b5` · 2026-12-08

기준판에 `python3 -I tools/ci/check_bootstrap.py --strict-paths`를 실행해 `BOOT-PATH` 6건과 종료 코드 1을 확인했다.

| 과제 | 기준판의 발견 | 수정 |
|---|---|---|
| T-OP-00 | 충돌 경로를 예로 든 `시험 …` 설명에서 `services/knowledge/**`와 `services/knowledge/release/**`를 실행 경로로 인식했다. | 경로와 크레이트의 명령 검사는 실행 명령에 적용한다. 충돌 시험 설명과 필수 시험 ID는 작업 명세에 남아 있다. |
| T-AP-03·T-AP-05 | 두 시험 명령이 사용하려는 `services/api/contract_test.sh`의 공급 과제가 선언되지 않았다. | 선행 과제 T-AP-01의 산출물과 충돌 경로로 실행기를 등록했다. 두 소비 과제는 `consumes`로 참조하며 수정 권한은 T-AP-01에 있다. |
| T-OP-05 | `tools/drills/circuit_breaker.sh`와 `tools/drills/rollback.sh`를 만들 수 있는 경로가 없었다. | 두 파일을 개별적으로 `allowed_paths`, `produces`, `conflict_paths`에 등록했다. |

[작업 원장](../../../docs/blueprint/proposals/설계검토_결과/tasks.json) · [작업 명세](../../../docs/blueprint/proposals/설계검토_결과/03_작업명세.md) · [CI](../../../.github/workflows/ci.yml)

## 재현과 결과

수정한 검사기로 기준판 작업 원장을 검사하면 T-OP-00 설명 두 건이 제외되고 실제 경로 결함 네 건으로 종료 코드 1을 반환한다. 수정한 작업 원장은 발견 0건과 종료 코드 0을 반환한다. 롤백 스크립트의 쓰기 허용 항목만 지운 임시 작업 원장은 산출물 선언이 남아 있어도 해당 경로의 `BOOT-PATH`와 종료 코드 1을 반환한다.

| 실행 | 결과 |
|---|---|
| `python3 -I tools/ci/check_bootstrap.py --selftest` | 위반 입력 14개가 의도한 규칙으로 실패하고 정상 입력 6개가 통과했다. |
| `python3 -I tools/ci/check_bootstrap.py --strict-paths` | 발견 0건. |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | 26개 통과. API 실행기 소유권·운영 스크립트 경로·CLI 범위 회귀 3개와 I15 출시 문구·I16 롤백 드릴 회귀 2개를 포함한다. |
| `python3 -m unittest discover -s tools/tests -v` 및 재검증 | 1,915개 중 1,909개 통과, 6개 건너뜀. 첫 실행에서 실패한 명세 시험 3개는 최종 작업 원장으로 다시 실행해 통과했다. 임시 파일 시험 3개는 작업 트리 안에 둔 별도 온톨로지 시험 사본을 사용해 시험 대상 밖에 임시 파일을 두고 다시 실행해 통과했다. 로컬 보관 원본이 필요한 5개와 구버전 botocore 전용 1개는 실행 조건이 없어 건너뛰었다. |
| 설계 묶음 및 제품 목적 정적 검사 | 설계 기계 검사 47/47, 존재 검사 72/72, 09 P01~P20 작업·증거 담당 연결 검사 통과. |
| 데몬 모의 실행 및 실행기 로컬 시험 | 모의 검사 695/695, 필수 시험 ID 33/33, `tools/daemon/runner_verify/tests` 103개 통과. |
| `cargo test --all --locked --offline` 및 별도 Cargo 작업공간 | 작업공간 574개 통과, 재생성 시험 1개 ignored. 규칙 순서 2개·시나리오 API 4개·온톨로지 실행기 4개 통과. |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 40개 통과. ShellCheck와 Docker Compose 부재로 각각 ShellCheck 시험과 실제 기동을 건너뛰었다. |

CI의 `design-specs`가 엄격 검사와 경로 회귀를 실행한다. 이 검사는 시험 명령에서 찾은 경로의 가용성을 정적으로 확인한다. API 계약 실행기와 리허설 스크립트 구현 및 실행은 각 담당 과제에 남아 있다. 첫 출시 완료는 [09 제품 목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 증거를 따르며, 이 기록은 작업 명세 감리의 증거다.
