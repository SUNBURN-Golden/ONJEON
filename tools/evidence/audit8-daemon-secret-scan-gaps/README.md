# Audit 8 데몬 비밀값 검사

## 최초 수정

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

## Fix round 2

- `gen.py`와 `schema_model.py` 전체를 각각 모의 인계했다. `6c11bfd`의 규칙은 두 파일을 `R-10`으로 반송했고, 새 규칙에서는 두 인계가 완료됐다. 공용 preflight에 두 경로 형태를 음성 사례로 추가했다. 단독 AWS 키의 양성 사례는 영숫자 키, 슬래시를 포함한 키, 슬래시로 시작하는 키를 포함한다. 이름 없는 값이 경로 형태와 겹치면 탐지 범위에서 빠지며, AWS 자격 이름이 붙은 대입은 별도 패턴으로 검사한다.
- `.gitattributes`가 UTF-16LE 파일을 UTF-8 blob으로 변환하는 임시 Git 저장소에서 `R-10`과 보존 0회를 검증했다. 이전 2,000,000바이트 경계와 심볼릭 링크 blob도 다시 검사했다. 정지 확인에서 검사한 트리를 커밋 전에 다시 검사한다. 검사 후 트리가 달라지면 커밋 전에 `tree_oid_mismatch`로 재시도하고 새 트리에서 일치 값이 발견되면 `R-10`으로 반송한다.
- 비 UTF-8 경로의 일반 파일은 모의 인계를 통과했다. 같은 종류의 경로에서 값이 탐지되면 경로를 이스케이프하여 UTF-8 저널에 기록했다. Git 조회의 일시적 시간 초과는 재시도 뒤 보존에 성공했다. 지속적인 blob 조회 실패, Git 실행·디코딩 오류, 커밋 전 시간 초과는 해당 단계의 실패 횟수를 높였고, 한도를 넘으면 `handoff_blocked`로 전이했다. 이 기록에는 일치한 값과 원래 Git 오류 상세가 없다.
- `6c11bfd`와 구조적으로 비교해 `daemon_rules.json`의 단독 AWS 패턴 한 개만 변경됐음을 확인하고 O13 회귀의 체크섬을 갱신했다.

| 검사 | 결과 |
| --- | --- |
| [보존·사전 검사 회귀](../../tests/test_daemon_secret_scan.py) 및 [실행기 정적 검사 회귀](../../daemon/runner_verify/tests/test_runner_verify.py) | 41개 통과. 실제 Git의 객체 읽기와 임시 인덱스만 사용하고 인계의 커밋·푸시는 모의 실행했다. |
| 프로젝트 Python | 1,849개 실행, 1,843개 통과, 기존 skip 6개. 작업 트리 밖 임시 파일을 요구하는 온톨로지 시험 3개를 제외했다. |
| 데몬 단위·모의 실행 | [단위 시험](../../daemon/reports/unittest.log) 320개, [모의 검사](../../daemon/reports/dry_run.log) 695개와 필수 ID 33/33 통과. |
| 실행기 단위 시험 | 38개 통과. 로컬 커밋·푸시를 요구하는 실행기 통합 시험은 제외했다. |
| Rust 및 계약 코드 생성 | 워크스페이스 565개 통과, ignored 1개. 별도 순서 시험 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과. 태그 호환 픽스처가 커밋을 만들기 때문에 전체 코드 생성 래퍼를 제외하고 해당 픽스처를 뺀 Python 시험 138개를 별도로 실행해 통과했다. |
| 정적 검사 | 공용 코어 13/13, 설계 묶음 기계 검사 47/47 및 존재 검사 72/72 통과. |

## Fix round 3

- 검토된 `34eb476`의 규칙으로 단독·일반 JSON 필드의 합성 40자리 AWS 값 누락과 기관 원장 CSV·공개 API 문서의 `R-10`을 재현했다. 초기 회귀 실행 6개에서 하위 사례를 포함해 실패 10건을 확인했다.
- 경로 모양 전체에 대한 예외를 제거했다. 회사명은 해당 CSV 필드에서, 공개 API 경로는 문서의 `POST` 경로 템플릿에서만 예외로 처리한다. 상대 경로·OpenAPI 참조의 명시적 구분자와 규칙에 명시된 공개 경로 및 합성 시험 로그 문맥을 확인한다. 두 파일 전체는 각각 모의 인계를 통과했다. 동일한 파일과 줄에 다른 합성 값을 넣으면 탐지되며, 실제 Git blob 검사도 `R-10`으로 반송하고 보존 커밋·푸시 호출은 각각 0건이었다.
- `34eb476`의 추적 트리에 보존 제외 경로를 적용하고 `git cat-file --batch`로 3,577개 blob을 읽었다. Audit 8 기준 `c4a8c3d` 규칙은 238개 파일에서 일치했다. 검토된 규칙은 두 제보 파일과 합성 SHA가 담긴 과거 시험 로그까지 241개 파일에서 일치했다. 최종 규칙의 일치 파일 집합은 기준과 동일했다. [공용 규칙](../../../docs/blueprint/proposals/설계검토_결과/daemon_rules.json) · [회귀 시험](../../tests/test_daemon_secret_scan.py).
- 구조 비교로 `daemon_rules.json`의 단독 AWS 패턴 한 개만 변경됐음을 확인했다. O13 회귀의 해당 체크섬을 갱신했다.

| 검사 | 결과 |
| --- | --- |
| 보존·사전 검사·실행기 정적 검사 회귀 | 44개 통과. 합성 형식 40개, 실제 blob 읽기, 2,000,000바이트 경계 및 읽기 실패를 다시 검증했다. |
| 프로젝트 Python | 1,852개 실행, 1,846개 통과, 기존 skip 6개. 작업 트리 밖 임시 파일을 요구하는 온톨로지 시험 3개를 제외했다. |
| 실행기 단위 시험 | 38개 통과. 로컬 커밋이나 푸시가 필요한 통합 시험은 제외했다. |
| 데몬 단위·모의 실행 및 명세 | 단위 시험 320개, 모의 검사 695개와 필수 ID 33/33, 공용 코어 정적 검사 13/13, 설계 묶음 기계 검사 47/47 및 존재 검사 72/72 통과. |
| Rust 및 코드 생성 | 워크스페이스 565개 통과, ignored 1개. 별도 순서 시험 2개, 시나리오 API 4개, 온톨로지 실행기 4개, 코드 생성 Python 138개 통과. 태그 호환 픽스처의 로컬 커밋을 피하기 위해 Rust의 전체 코드 생성 래퍼와 해당 픽스처를 제외했다. |
| Compose | 정적 시험 40개 통과, 환경에 따른 skip 1개. Docker Compose가 없어 실제 기동은 생략했다. |

## Fix round 4

- 검토된 `9c2a3b0`에서 BOM이 있는 Git blob의 토큰 탐지 누락, JSON 증거 문자열의 따옴표 대입 누락, 정상 결과 봉투의 `R-10` 반송을 재현했다.
- Git이 변환하지 않은 UTF-16·UTF-32 blob의 양쪽 바이트 순서에서 합성 토큰이 탐지됐다. 인계는 `R-10`을 반환하고 보존 커밋·푸시를 각각 0회 호출했다. 정상 UTF-16 blob은 인계를 통과했고, 잘린 UTF-16 blob은 정지 확인 재시도 한도를 넘겨 `handoff_blocked`로 전이했다.
- CLI는 보고서와 요약의 이스케이프된 문자열을 디코딩해 쓰기 전에 검사한다. 증거의 중첩 값·키 또는 요약에 JSON 따옴표 대입을 넣으면 종료 코드 1과 값이 없는 `static_checks.log`만 남는다. 정상 보고서는 일반 digest와 짧은 값이 담긴 JSON 문자열을 포함해 산출물 6개를 생성했다.
- `packages/schemas/codegen/evidence/rule02.log`가 포함된 결과 봉투는 `pr_open`에 도달했다. 같은 봉투의 별도 AWS 형태 합성 값과 확장자가 달라진 경로 모양은 탐지됐다. 추적 경로 3,596개를 비교한 결과 Audit 8 기준 `c4a8c3d`와 최종 규칙에서 일치 경로는 0개였다. 검토된 규칙은 제보 경로 1개와 일치했다. 규칙 구조 비교에서 단독 AWS 패턴 한 개만 바뀌었고 O13 회귀의 해당 체크섬을 갱신했다.

| 검사 | 결과 |
| --- | --- |
| 보존·실행기·O13 집중 회귀 | 62개 통과. 실제 Git blob을 읽었고 인계 커밋·푸시는 대역으로 검증했다. |
| 프로젝트 Python | 1,856개 실행, 1,850개 통과, 기존 skip 6개. 전체 발견 실행에서 실패한 세 시험은 모두 작업 트리 밖 임시 파일을 요구하는 `test_ontology_check_tempfile` 사례였다. 해당 세 시험을 제외해 다시 실행했다. |
| 실행기 단위 시험 및 CLI | 단위 시험 39개 통과. 로컬 커밋·푸시가 필요한 통합 시험은 제외했다. `run.sh --scenario R7 --no-cli`는 종료 코드 0과 산출물 6개를 반환했고 벤더 CLI 검사 6개는 미확인으로 기록했다. |
| 데몬 모의 실행 및 명세 | 모의 검사 695개와 필수 ID 33/33, 공용 코어 정적 검사 13/13, 설계 묶음 기계 검사 47/47 및 존재 검사 72/72 통과. |
| Rust 및 코드 생성 | 워크스페이스 565개 통과, ignored 1개. 별도 순서 시험 2개, 시나리오 API 4개, 온톨로지 실행기 4개와 온톨로지 제약 검사 통과. 로컬 커밋을 생성하는 태그 호환 픽스처를 제외해 코드 생성 Python 시험 138개를 별도로 실행했다. |
| Compose | 정적 시험 40개 통과, 환경에 따른 skip 1개. |

```sh
python3 -m unittest -v tools/tests/test_daemon_secret_scan.py
python3 -m unittest -v tools.daemon.runner_verify.tests.test_runner_verify.StaticChecks \
  tools.daemon.runner_verify.tests.test_runner_verify.Cli.test_runner_withholds_quotes_escaped_by_json_serialization \
  tools.daemon.runner_verify.tests.test_runner_verify.Cli.test_runner_writes_all_outputs_when_reporting_checks_pass
```

## Fix round 5

- `91fc909`의 코드에서 새 회귀 5개로 실패 8건을 재현했다. 이전 픽스처 시험은 여러 합성 값을 한 파일에 이어 썼다. 이번 시험은 40개 corpus 사례를 하나씩 `json.dumps`로 직렬화한 유효한 픽스처와 보고서에 넣어 각각 대조했다.
- 공용 검사기가 JSON 문자열 리터럴의 이스케이프를 한 번 푼다. 따옴표가 있는 합성 `api_key` 대입을 JSON 키나 중첩 값에 넣었을 때 보존과 보고서 검사가 모두 차단했다. 값이 짧은 대입과 `sha256`에 대입된 digest가 포함된 JSON 문자열은 통과했다. 닫히지 않은 문자열의 이스케이프 따옴표는 리터럴 시작으로 다시 검사하지 않으며, 뒤의 대입은 계속 찾는다.
- 실제 Git이 보관한 BOM 없는 UTF-16LE/BE·UTF-32LE/BE blob 네 개에서 합성 토큰을 찾았다. 각 blob은 토큰 앞에 ASCII가 아닌 텍스트를 담았다. 인계는 `R-10`으로 반송됐으며 커밋·푸시 호출은 각각 0회였다. BOM 유무와 양쪽 바이트 순서를 조합한 일반 파일 여덟 개는 인계를 통과했다. 바이트 정렬에 맞는 ASCII 구간을 기준으로 BOM 없는 인코딩의 검사 후보를 고른다. 직렬화한 corpus 40개와 BOM 없는 인코딩 4개의 조합 160개도 인메모리 검사에서 탐지됐다.
- 추적 경로 3,596개에서 비밀 패턴과 일치한 경로는 0개였다. 새 디코딩 후보인 추적 파일 192개를 이전 판정과 비교해 추가·제거된 일치가 없음을 확인했다.

| 검사 | 결과 |
| --- | --- |
| 보존·실행기·O13 집중 회귀 | 65개 통과. 실제 Git blob 읽기와 모의 인계의 보존 호출 수를 확인했다. |
| 프로젝트 Python | 1,859개 실행, 1,853개 통과, 기존 skip 6개. 작업 트리 밖 임시 파일이 필요한 온톨로지 시험 3개는 제외했다. 닫히지 않은 문자열 처리를 보강한 뒤 데몬 관련 시험을 다시 실행했다. |
| 실행기 단위 시험 및 CLI | 단위 시험 39개 통과. `run.sh --scenario R7 --no-cli`는 종료 코드 0과 산출물 6개를 반환했고 벤더 CLI 검사 6개를 미확인으로 기록했다. |
| 데몬 및 명세 | 단위 시험 320개, 모의 검사 695개와 필수 ID 33/33, 코어 정적 검사 13/13, 설계 묶음 기계 검사 47/47과 존재 검사 72/72 통과. |
| Rust 및 코드 생성 | 워크스페이스 565개 통과, ignored 1개. 별도 순서 시험 2개, 시나리오 API 4개, 온톨로지 실행기 4개, 온톨로지 제약 검사 및 코드 생성 Python 시험 138개 통과. |
| Compose 및 원장 | Compose 정적 시험 40개 통과, 환경에 따른 skip 1개. 기관 원장 검사 통과. |

커밋·푸시를 요구하는 실행기 통합 시험과 태그 호환 픽스처는 실행 범위에서 제외했다. Rust 워크스페이스에서는 태그 호환 픽스처가 포함된 Python 래퍼를 건너뛰고 나머지 코드 생성 시험을 별도로 실행했다.

## Fix round 7

- 푸시 전(`handoff._push_part`)에도 `Git.commit_tree_oid(worktree, wip_commit_sha)`로 실제 WIP 커밋의 트리를 조회해 다시 비밀값 검사를 수행한다. `MockGit`은 `git_write_tree_oid`로 계산한 트리 스냅샷과 커밋별 트리 OID를 보관하고, `RealGit`은 `GIT_NO_REPLACE_OBJECTS=1`로 커밋 객체를 확인해 실제 트리를 읽는다. 재시작 복구의 두 지점(`after_local_commit_unrecorded`·`after_local_commit_recorded`)과 `handoff_blocked`의 `recovery_decision(action=retry)`에서 이전 규칙이 놓친 합성 `gho_` 토큰이 든 기존 WIP 커밋을 재사용할 때 작업 트리가 바뀌거나 `git replace`가 있어도 푸시 전에 `R-10`으로 차단하고 푸시 호출을 0건으로 유지한다. 커밋·트리 조회 실패나 시간 초과는 `preserve_push_failed` 재시도 뒤 한도를 넘으면 푸시 없이 `handoff_blocked`로 멈춘다.
- `RealGit.preserve_commit`은 `commit-tree`와 ref 갱신 전에 현재 브랜치·`HEAD` ref를 대조해 같은 트리·메시지의 WIP 커밋이 이미 기록돼 있으면 ref만 정합화해 재사용한다. 최종 `rev-parse <commit>^{tree}` 시간 초과, `update-ref --no-deref HEAD` 전후 시간 초과, 브랜치 ref 갱신 직후 시간 초과에서 재시도가 중복 WIP 커밋을 만들지 않고 첫 커밋 1건만 푸시함을 회귀 시험으로 확인했다. 같은 트리라도 새 임대 메시지에서는 새 WIP 커밋을 구분해 생성하며 비ASCII 작성자 커밋도 정상 정합화한다.
- [보존·재시작·ref 정합성 회귀](../../tests/test_daemon_secret_scan.py), [데몬 단위 시험](../../daemon/reports/unittest.log), [모의 실행](../../daemon/reports/dry_run.log)을 갱신했다.

| 검사 | 결과 |
| --- | --- |
| [보존·재시작·ref 정합성 회귀](../../tests/test_daemon_secret_scan.py) | 49개 통과. 임시 디렉터리 로컬 Git plumbing과 모의 푸시로 두 재시작 지점, `recovery_decision` 재시도, `git replace` 우회 차단, 푸시 전 검사 시간 초과, ref 갱신 후 시간 초과 4종을 검증했다. |
| 프로젝트 Python (`unittest discover -s tools/tests`) | 1,868개 실행, 1,862개 통과, 기존 skip 6개, 실패 0개. |
| 실행기 전체 시험 (`unittest discover -s tools/daemon/runner_verify/tests`) | 89개 통과(단위 시험·정적 검사·R1~R22 전체 시나리오 포함). `run.sh --scenario R4,R11,R14,R15,R16 --no-cli`도 종료 코드 0(검사 167건 중 실패 0, 미확인 1, GAP 0, 정적·로그 검사 통과). |
| 데몬·명세·원장 | 단위 시험 320개, 모의 검사 695개와 필수 ID 33/33, 코어 정적 검사 13/13, 설계 묶음 기계 검사 47/47과 존재 검사 72/72, 기관 원장 검사 통과. |

이 라운드에서는 Rust·스키마·Compose 코드를 변경하지 않았으므로 해당 스위트는 별도 재실행하지 않았다(`tools/tests`의 온톨로지 실행기 시험은 포함 실행).

## Fix round 8

- **미푸시 조상 커밋 비밀값 검사**: `Git.iter_unpushed_commit_files(worktree, commit_ref, base_sha, *, skip_tree_oid=None)` 포트를 추가하고 `handoff.py`의 `confirm_quiescent`·`_commit_part`·`_push_part` 모두에서 대상 트리뿐 아니라 저장소의 `lease_record.base_sha` 이후 미푸시 커밋 그래프(`git rev-list <tip> --not <base_sha>`)의 모든 새 blob·커밋 헤더(`author`/`committer`)·커밋 메시지를 대체 객체 없이(`GIT_NO_REPLACE_OBJECTS=1`) 검사하도록 보강했다. 빌더가 비밀값을 커밋한 뒤 후속 로컬 커밋에서 제거하거나, `.env` 등 보존 제외 파일을 커밋하거나, 병합 부모·고아 커밋·커밋 메시지/작성자 헤더에 비밀값을 넣어도 커밋·푸시 전에 `R-10`으로 차단한다. 재시작 복구(`after_local_commit_unrecorded`·`after_local_commit_recorded`) 및 `recovery_decision(action=retry)`에서도 `git replace`와 로컬 `refs/remotes/origin/main` 변조를 무시하고 미푸시 조상을 검사해 푸시 0건으로 차단한다. `base_sha` 누락·오류나 Git 시간 초과는 `preserve_scan_incomplete`로 닫힌 실패 처리한다.
- **따옴표 자격 대입의 점(`.`) 포함 키 탐지**: `daemon_rules.json`의 자격 대입 패턴이 따옴표(`"`·`'`)로 감싼 값에서 점(`.`)을 허용하도록 수정하고, SendGrid `SG.<16+>.<16+>` 접두어 패턴을 추가했다. Twilio SendGrid 문서의 69자리 JSON 응답 형식(`{"api_key": "SG.<22>.<43>", ...}`), 일반 점 포함 JSON `"api_key"`, 중첩 이스케이프 JSON 문자열, 따옴표 없는 `SENDGRID_API_KEY=SG....` 모두 정적 검사·모의 인계·실제 인계·결과 봉투·저널 마스킹에서 탐지된다. 따옴표 없는 코드 속성 접근(`token = self.credentials.token(...)`, `token = base64.b64encode(...)`)과 짧은 점 포함 값은 음성으로 유지했다.
- **단독 AWS 패턴의 정상 결과 경로 오탐 해소**: 기존 하드코딩 예외 목록 대신 대소문자 혼합 필수(`(?=[A-Za-z0-9+/]{0,39}[A-Z])(?=[A-Za-z0-9+/]{0,39}[a-z])`), 상대 경로(`./`·`../`)·OpenAPI 참조(`#/`) 경계, 파일 확장자/하이픈/점 구분자 경계(`(?<![A-Za-z0-9][.-])`·`(?![.-][A-Za-z0-9])`)를 적용하고 확장자 없는 `schema_model.py` 속성 경로(`properties/required/additionalProperties (false ...)`)만 괄호 문맥 예외로 남겼다. `src/consumer/coverage/benefitdetailmodel.json`, `src/consumer/coverage/BenefitDetailModel.json`, `packages/schemas/codegen/evidence/rule02.log` 등이 모의 결과 봉투에서 `pr_open`에 도달하며, 전체 추적 경로 3,596개에서 일치 0건, 전체 추적 파일(보존 제외 적용)의 일치 파일 집합(238건)이 Audit 8 기준 `c4a8c3d`와 정확히 일치하고 최근 커밋 200건의 작성자·메시지 오탐 0건을 확인했다.
- `daemon_rules.json`의 구조 비교로 `e38d12d` 및 `c4a8c3d` 대비 `preserve_manifest.secret_patterns.patterns`만 변경됐음을 확인하고 O13 체크섬과 [데몬 단위 시험](../../daemon/reports/unittest.log)·[모의 실행](../../daemon/reports/dry_run.log)을 갱신했다.

| 검사 | 결과 |
| --- | --- |
| [보존·미푸시 조상·패턴 회귀](../../tests/test_daemon_secret_scan.py) 및 실행기 정적·실제 인계 회귀(`StaticChecks`) | 66개 통과(신규 회귀: 미푸시 조상 삭제/제외파일/병합/고아/헤더·메시지, 재시작·재시도+`git replace`+ref 변조, SendGrid 69자리·일반 점 포함 JSON `"api_key"`, 40자리 경로 스템 8종, 실제 프로세스·원격 인계 차단). |
| 프로젝트 Python (`unittest discover -s tools/tests`) | 1,875개 실행, 1,869개 통과, 기존 skip 6개, 실패 0개. |
| 실행기 전체 시험 (`unittest discover -s tools/daemon/runner_verify/tests`) | 91개 통과(단위 시험·정적 검사·실제 미푸시 조상 인계 차단·R1~R22 전체 시나리오 포함). `run.sh --scenario R4,R11,R14,R15,R16 --no-cli` 종료 코드 0(검사 167건 중 실패 0, 미확인 1, GAP 0, 정적·로그 검사 통과). |
| 데몬·명세·원장 | 단위 시험 320개, 모의 검사 695개와 필수 ID 33/33, 코어 정적 검사 13/13, 설계 묶음 기계 검사 47/47과 존재 검사 72/72, 기관 원장 검사 통과. |

이 라운드에서도 Rust·스키마·Compose 코드를 변경하지 않았으므로 해당 스위트는 별도 재실행하지 않았다(`tools/tests`의 온톨로지 실행기 시험은 포함 실행).

## Fix round 9

- **Git 스테이징 경고(읽을 수 없는 디렉터리 등) 닫힌 실패 처리**: `510e5f3` 기준 `RealGit.included_files`가 `chmod 000` 디렉터리를 품은 작업 트리에서 `git add -A`의 stderr 경고(`warning: could not open directory`)를 버리고 종료 코드 0을 수락해 부분 트리(`{'ok.txt': 'ok\n'}`)만 반환함을 재현했다. `RealGit._preserve_git`와 `_optional_ref`가 종료 코드 0이어도 stderr가 비어 있지 않으면 원문 stderr를 노출하지 않고 `CommitFailed("git_error")`로 닫힌 실패 처리하도록 수정했다. `git_write_tree_oid`는 `git add -A` 호출에만 `GIT_CONFIG_COUNT`로 `core.safecrlf=false`를 전달해 무해한 줄바꿈 경고(`core.autocrlf=true` 환경의 비UTF-8 경로 포함)만 억제하고, `000`·`111`·`444`(하위 디렉터리 포함) 디렉터리 및 추적 디렉터리 권한 상실 등 모든 읽기 불가 경고가 정지 확인·보존 커밋을 차단해 부분 트리 커밋·푸시를 막도록 했다. `FsWorktree.set_readonly`가 비검색 디렉터리(`444` 등) 하위 `lstat` 오류로 격리 단계에서 중단되지 않고 루트 쓰기 금지와 자격 회수를 마친 뒤 정지 확인에서 `handoff_blocked`로 전이하도록 보강했고, `make_writable`은 정리 시 디렉터리 읽기 권한(`0o700`)도 복구한다. 제외 대상 디렉터리(`node_modules/` 등)의 권한 제한은 정상 인계를 막지 않는다.
- **단독 AWS 키 단일 대·소문자 및 숫자·기호 조합 탐지 복원**: `510e5f3`에서 대소문자 혼합 필수 조건 때문에 단일 대문자·단일 소문자·숫자+기호 40자리 비hex 값 5종이 공용 검사(`count=0`)와 실행기 정적 검사(`secrets_absent=[]`) 모두에서 누락됨을 재현했다. `daemon_rules.json`의 단독 AWS 키 패턴에서 대소문자 혼합 lookahead를 제거하고, Round 8의 경로·확장자·구분자 경계(`(?<![A-Za-z0-9][.-])`, `(?!(?<=\.)/)`, `(?!(?<=\#)/)`, `(?![.-][A-Za-z0-9])`)를 유지한 채 문서화된 5건의 문맥 한정 공개 값(`excluded_or_historical.csv` 회사명 필드, `C_life.md` `POST` 경로 템플릿, `gen.py` Dart 출력 경로, `schema_model.py` 속성 설명 괄호 문맥, `before.log`의 `sha='g'*40` 시험 로그)만 예외로 뒀다. `secret_scan_preflight.py`의 양성 corpus를 48건(단일 대문자·단일 소문자·숫자+기호 조합 5건 추가)으로 늘리고, Round 8에서 단일 대소문자 예외에 의존해 넣었던 음성 사례 2건(`result-path-extensionless-lower`·`r2-object-path`)을 제거했으며, 대소문자 혼합 조건을 다시 넣는 변이 시험을 추가했다.
- 전체 추적 경로 3,596개에서 일치 0건, 전체 추적 파일 3,577개(보존 제외 적용)의 일치 파일 집합(238건)이 Audit 8 기준 `c4a8c3d`와 정확히 일치하며 최근 커밋 200건의 메타데이터 오탐 0건을 확인했다. `daemon_rules.json` 구조 비교로 `510e5f3` 및 `c4a8c3d` 대비 `preserve_manifest.secret_patterns.patterns`만 변경됐음을 확인한 뒤 O13 체크섬과 [데몬 단위 시험](../../daemon/reports/unittest.log)·[모의 실행](../../daemon/reports/dry_run.log)을 갱신했다.

| 검사 | 결과 |
| --- | --- |
| [보존·스테이징 경고·단독 AWS 회귀](../../tests/test_daemon_secret_scan.py) 및 실행기 정적·어댑터 회귀(`StaticChecks`, `Adapters`) | 82개 통과(신규 회귀: `git add` 종료 0 + stderr 경고, `000`·`111`·`444`·추적 디렉터리·커밋 직전 권한 상실, 제외 디렉터리 `000` 허용, 단일 대·소문자 및 숫자+기호 40자리 단독 AWS 키 5종과 혼합 대소문자 변이 거부, 실제 데몬 프로세스·원격 인계 차단). |
| 프로젝트 Python (`unittest discover -s tools/tests`) | 1,880개 실행, 1,874개 통과, 기존 skip 6개, 실패 0개. |
| 실행기 전체 시험 (`unittest discover -s tools/daemon/runner_verify/tests`) | 93개 통과(단위 시험·정적 검사·실제 읽기 불가 디렉터리 및 단일 대소문자 AWS 키 인계 차단·R1~R22 전체 시나리오 포함). `run.sh --scenario R4,R11,R14,R15,R16 --no-cli` 종료 코드 0(검사 167건 중 실패 0, 미확인 1, GAP 0, 정적·로그 검사 통과). |
| 데몬·명세·원장 | 단위 시험 320개, 모의 검사 695개와 필수 ID 33/33, 코어 정적 검사 13/13, 설계 묶음 기계 검사 47/47과 존재 검사 72/72, 기관 원장 검사 및 추적 비밀 경로 검사 통과. |

이 라운드에서도 Rust·스키마·Compose 코드를 변경하지 않았으므로 해당 스위트는 별도 재실행하지 않았다(`tools/tests`의 온톨로지 실행기 시험은 포함 실행).
