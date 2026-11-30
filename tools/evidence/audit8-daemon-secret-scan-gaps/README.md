# Audit 8 데몬 비밀값 검사

실제 보존 어댑터는 임시 인덱스에 포함된 파일을 하나씩 끝까지 읽고, 심볼릭 링크는 링크의 대상 문자열을 검사한다.
읽기 오류가 정지 확인 중 발생하면 `quiescence_failed`, 커밋 직전 재검사 중 발생하면 `preserve_commit_failed`로 처리한다.
각 재시도 한도를 소진하면 `handoff_blocked`에 머문다. 오류 상세와 일치한 값은 판정 기록에 쓰지 않는다.

공용 규칙의 합성 자격증명 사례 38개를 인계 파일·수신 봉투·저널과 실행기 정적 검사에 적용했다.
기존 표준 길이 `github_pat_`·JSON `"api_key"` 사례에 더해 길이가 짧은 `github_pat_` 후보,
`gho_`, AWS 40자리 단독 키, PGP 아머 헤더를 검증한다. Git OID와 digest 필드의 기존 음성 사례를 유지한다.
모의 결과 봉투와 실행기 스탠드인의 `head_sha`는 실제 Git OID와 같은 40자리 hex 형식으로 맞췄다.
이름 없는 AWS 키의 모양은 일반 40자리 비hex Base64 문자열과 겹칠 수 있다. 보존 검사에는 개별 파일 전체를 읽을 메모리가 필요하다.

## 실행 결과

| 검사 | 결과 |
| --- | --- |
| [보존·사전 검사 회귀](../../tests/test_daemon_secret_scan.py) 및 [실행기 정적 검사 회귀](../../daemon/runner_verify/tests/test_runner_verify.py) | 28개 통과. 이전 2,000,000바이트 경계 뒤와 경계를 가로지르는 값은 R-10으로 반송됐다. 파일 열기·읽기·링크 읽기 실패의 재시도와 보존 차단도 확인했다. |
| 이전 동작 재현 | 기존 규칙에서 새 사례 9개 누락을 검출했다. 2,000,000바이트 자르기 변이는 회귀 1개, 읽기 오류를 빈 파일로 바꾸는 변이는 회귀 2개가 검출했다. |
| [데몬 단위 시험](../../daemon/reports/unittest.log) 및 [모의 실행](../../daemon/reports/dry_run.log) | 320개 시험 통과, 모의 검사 695개 통과, 필수 ID 33/33. |
| 프로젝트 Python | 작업 트리 안에서 1,837개 실행, 1,831개 통과, 기존 skip 6개. 전체 1,840개 실행에서 작업 트리 밖 임시 파일을 요구한 `test_ontology_check_tempfile.py`의 실패 3개를 확인해 재실행에서 제외했다. |
| 실행기 단위 시험 | 커밋·푸시가 필요 없는 33개 통과. 로컬 커밋이나 푸시를 요구하는 통합 시나리오는 제외했다. |
| Rust | 작업 트리 안의 출력 경로와 Git 차단 가드로 워크스페이스 565개 통과, 픽스처 재생성 1개 ignored. 별도 워크스페이스의 순서 시험 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과. |
| 정적 검사 | 공용 코어 13/13, 설계 묶음 기계 검사 47/47 및 존재 검사 72/72. 패턴 목록을 제외한 규칙 JSON은 기준 리비전과 동일했다. |

첫 Rust 실행은 환경의 공유 빌드 경로를 사용했고, 스키마 호환 시험이 임시 픽스처 저장소에서 로컬 커밋을 생성했다.
이후에는 작업 트리 안의 빌드 경로와 Git 차단 가드를 적용했고 해당 Rust 래퍼 시험을 제외했다.
임시 커밋이 없는 코드 생성 Python 시험 138개는 따로 실행해 통과했다. 작업 트리 HEAD는 `c4a8c3d`로 유지됐다.

```sh
python3 -m unittest tools/tests/test_daemon_secret_scan.py tools.daemon.runner_verify.tests.test_runner_verify.StaticChecks -v
python3 -m unittest tools/tests/test_daemon_dry_run.py -v
python3 -I tools/daemon/dry_run.py --rules docs/blueprint/proposals/설계검토_결과/daemon_rules.json --tasks tools/daemon/mock_tasks.json --scenario all --require-all --quiet
```

이 기록은 [09 제품 목적 대응표 §5](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md#5-출시-완성품이-아닌-것혼동-방지)의 T-OP-08 축 5 개발 도구 기록에 해당한다.

## Fix round 1

- `apps/mobile/pubspec.yaml`의 상대 경로와 `packages/schemas/openapi/personal.v1.yaml`의 `$ref`를 수정 전 규칙으로 각각 모의 인계해 `R-10`을 재현했다. 수정 후 두 파일 전체가 모의 인계를 통과했고, 슬래시로 시작하는 키를 포함해 단독 AWS 키와 JSON에 담긴 키가 계속 탐지됐다. 문법으로 경계를 표시하지 않은 경로 같은 문자열과 AWS 공개 시험 벡터는 키 모양과 겹칠 수 있다.
- 시나리오와 요약에 합성 값을 넣고 CLI가 종료 코드 1을 반환하며 안전한 `static_checks.log`만 쓰는지 확인했다. 정적 검사 로그와 최종 JSON에만 생기는 패턴도 쓰기 전에 탐지됐다. 정상 실행에서는 산출물 6개를 모두 썼다.
- 읽을 수 없는 소스·시험 파일·픽스처는 정적 검사 위반으로 남았고 뒤의 읽을 수 있는 입력도 검사했다. 소스 누락을 주입한 CLI는 JSON 보고서와 정적 검사 로그에 위반을 쓰고 종료 코드 1을 반환했다.
- `470fd8d`와 구조적으로 비교해 규칙 JSON의 단독 AWS 키 패턴 한 개만 바뀌었음을 확인하고 O13 회귀의 해당 파일 체크섬을 갱신했다.

| 검사 | 결과 |
| --- | --- |
| 프로젝트 Python | 1,839개 실행, 1,833개 통과, 기존 skip 6개. 작업 트리 밖 임시 파일을 전제로 한 온톨로지 시험 3개를 제외했다. |
| 실행기 단위 시험 | 38개 통과. `run.sh --scenario R7 --no-cli`도 종료 코드 0을 반환하고 산출물 6개를 생성했다. CLI 재현 항목 6개는 미확인으로 기록됐다. |
| 데몬 모의 실행 및 정적 검사 | 모의 검사 695개 통과, 필수 ID 33/33. 공용 코어 정적 검사 13/13, 설계 묶음 기계 검사 47/47 및 존재 검사 72/72. |
| Rust 및 계약 코드 생성 | 워크스페이스 565개 통과, ignored 1개. 별도 순서 시험 2개, 시나리오 API 4개, 온톨로지 실행기 4개, 계약 코드 생성 Python 138개 통과. |

로컬 커밋·푸시를 요구하는 실행기 통합 시험과 태그 호환성 픽스처 시험을 제외했다. Rust의 전체 Python 코드 생성 래퍼 대신 커밋이 필요 없는 Python 시험을 실행했다.
