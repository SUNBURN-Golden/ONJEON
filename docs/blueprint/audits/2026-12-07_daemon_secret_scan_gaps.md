# Audit 9 — 개발 데몬 비밀값 검사 공백

2026-12-07. BLUEPRINT §9.5와 09 §5의 T-OP-08 축 5 운영 기록이다.
[제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md#5-출시-완성품이-아닌-것혼동-방지).

**설계 책임자 승인 대기.** 병합 전 `daemon_rules.json`의 패턴과 보존 스캔·커밋 절차 설명에 대한 승인이 필요하다.
Fix round 3의 규칙 파일은 검토받은 JSON과 대조해 패스워드와 Authorization Bearer 정규식 두 항목만
바뀐 것을 확인했다. O13 회귀의 규칙 파일 해시를 갱신했다.
[변경 규칙](../proposals/설계검토_결과/daemon_rules.json#L318).

| 감사 지적 | 수정 및 검증 |
|---|---|
| JSON 토큰, AWS secret access key, Bearer, GitHub·`sk-` 계열, 16자 미만 패스워드 | 공백을 포함한 JSON 토큰과 캐럿 또는 `none` 뒤 구두점이 있는 짧은 패스워드를 탐지한다. 변수·템플릿·가림 표기는 값 전체가 해당 형식일 때 제외한다. AWS의 40자리 키, 짧은 Authorization Bearer, GitHub OAuth·fine-grained·app 및 `sk-` 형태를 합성 사례로 확인했다. |
| 종전 파일당 2,000,000바이트 제한 | 임시 인덱스가 가리키는 blob을 파일별로 끝까지 읽는다. 경계에 걸친 일치, 2 MiB 뒤의 일치, 비 UTF-8 바이트 뒤의 일치, 일반 대용량 파일, 심볼릭 링크 대상과 스테이징 후 작업 파일이 사라진 경우를 로컬 Git에서 검사했다. |
| 스캔과 보존 커밋의 트리 일치 | 정지 확인에서 두 OID가 같을 때 두 번째 트리의 blob을 검사한다. 통과한 OID를 보존 커밋에 전달한다. blob을 읽는 도중 작업 파일을 합성 자격값으로 바꾼 시험에서 보존 인덱스와 `commit-tree` 인수가 원래 blob과 트리를 가리키는 것을 확인했다. |
| blob 읽기 시간 초과 | `git cat-file`의 subprocess 시간 초과를 주입했다. 기존 재시도 한도에 따라 네 번째 실패에서 `handoff_blocked`에 도달했고, 보존 커밋·푸시 호출과 부분 출력 기록은 0건이었다. |
| 사전의 값만 검사 | 중첩된 문자열 키와 값, 문자열 키와 값으로 된 자격 대입을 검사한다. 결과·전환 신호·하트비트는 R-10으로 반송하며 중복 처리 기록에 올리지 않는다. 저널은 탐지한 키의 항목을 제거하고 탐지한 값은 가리며, 탐지 건수만 남긴다. |
| 음성 증거와 대용량 체크섬 | 일반 digest·체크섬, 빈 대입, 셸 변수·가림 표기, 소스 참조, 토큰 접두사만 있는 문자열을 통과시킨다. 2 MiB가 넘는 단일 행 체크섬 목록은 통과하고 마지막에 붙인 합성 자격값을 탐지한다. digest 후보마다 바로 앞 대입만 검사한다. |

### Fix round 2

- 콜론 뒤 LF 또는 콜론 앞뒤 CRLF가 있는 JSON의 짧은 패스워드를 탐지한다. 두 경우 모두 모의 인계는 R-10으로 반송했고 보존 커밋·푸시 호출은 0건이었다.
- 따옴표 없는 점 구분 식별자(예: `config.password`)를 소스 참조로 처리한다. 긴 속성 체인을 포함한 모의 인계는 보존을 마쳤고, 따옴표로 감싼 같은 형태의 패스워드와 구두점이 있는 짧은 값은 탐지했다.
- 중첩 필드의 전체 문자열이 32/64자리 hex인 digest는 결과·전환 신호·하트비트에서 수락하고 저널에 그대로 기록한다. 다른 필드의 bare 키, digest 필드에 들어간 제공자 형식의 키, 배열 원소와 더 긴 문자열에 포함된 bare 키는 계속 탐지한다.

새 회귀를 적용한 뒤 기존 구현에서 23개 하위 사례 실패를 재현했다. CLI 사전 검사도 여러 줄 JSON,
속성 참조, 중첩 객체의 digest를 대조한다.

모든 자격 문자열은 실행 중 생성한 합성 값이다. 스캔 도중 작업 파일을 변경하는 회귀는 임시 Git 인덱스·트리·blob을
사용하고 커밋 객체 생성·ref 갱신·푸시 호출을 대체했다. T-OP-09에서 Git 커밋·푸시를 수행하는 시나리오는 이번 검증 범위 밖이다.
[회귀 시험](../../../tools/tests/test_daemon_secret_scan.py) · [CLI 사전 검사](../../../tools/daemon/runner_verify/secret_scan_preflight.py).

| Fix round 2 실행 증거 | 관측 결과 |
|---|---|
| 비밀값 회귀 | 29개 통과. 사전 검사는 합성 양성 52개와 음성 40개를 확인했다. |
| 체크섬 스캔 CPU 시간 (Fix round 1) | 같은 체크섬 대입 행으로 채운 약 20·40·80 KB에서 0.0024·0.0047·0.0092초, 2 MiB에서 0.2463초를 관측했다. 크기마다 세 번 실행한 최솟값이다. |
| [모의 데몬 시나리오](../../../tools/daemon/reports/dry_run.log) | 검사 695건 통과, 필수 시험 ID 33/33, 누락·미등록·중복 0건 |
| [모의 데몬 단위 시험](../../../tools/daemon/reports/unittest.log) | 320개 통과. 소스 내용 해시와 기준 커밋을 두 보고서에 기록했다. |
| Python 전체 도구 시험 | 1,921개 실행, 실패·오류 0, 건너뜀 6개. 보관소 구성 의존 5개와 구버전 botocore 전용 1개다. |
| 정적 검사 및 실행기 시험 | 코어 정적 검사 13/13, 커밋·푸시 없는 실행기 시험 27개, 명세 기계 검사 47/47·존재 검사 72/72 통과 |
| Rust | 워크스페이스 574개 통과·기존 무시 1개, JSON 순서 2개·시나리오 API 4개·온톨로지 4개 통과 |

### Fix round 3

- 생성 Rust의 `pub password: Option<String>,`와 Dart의 조건부 직렬화 참조를 각각 모의 인계에서
  통과시켰다. 스테이징 경로가 Python 소스일 때만 소문자 `password`에 대한 속성 참조를 제외한다.
  설정 파일의 점 구분 값과 `DB_PASSWORD` 대입은 R-10으로 반송하며 보존 커밋·푸시는 0건이다.
  셸 위치 인자, 셸 매개변수 확인과 문서의 환경 변수 참조에도 음성 회귀를 추가했다.
- 이스케이프된 JSON 키와 콜론 뒤 줄바꿈이 있는 Authorization의 짧은 값을 탐지한다.
  같은 JSON 키가 뒤에서 반복될 때에도 먼저 나온 값을 검사한다. 모의 인계와 실제 임시 Git 인덱스의
  blob 스캔을 모두 검증했다.
- 파일 큐는 처리 결과와 별개로 보관 직전의 메시지 내용을 검사한다. 탐지한 키의 항목은 제거하고
  탐지한 값은 가린 사본으로 이동한다. 안전한 구조를 남길 수 없으면 가림 표기만 보관한다.
  R-10 하트비트에서 일반 드레인, 처리 직후 중단 후 재전달, 보관 사본 이동 실패 후 재전달을 검증했다.
  사본, 결과 파일과 저널에 합성 비밀값이 없고 정상 항목은 사본에 남았다.

새 회귀 네 개를 검토본에서 실행해 하위 사례 14개 실패를 재현했다.
변경하지 않은 추적 파일 3,615개를 읽기 전용으로 비교했다. 보고된 파일 6개의 패스워드 오탐이 사라졌고
새 패스워드 일치는 없었다.

| Fix round 3 실행 증거 | 관측 결과 |
|---|---|
| 비밀값 회귀와 CLI 사전 검사 | 회귀 32개 통과, 합성 양성 57개와 음성 46개 확인 |
| [모의 데몬 시나리오](../../../tools/daemon/reports/dry_run.log) · [단위 시험](../../../tools/daemon/reports/unittest.log) | 검사 695건과 필수 시험 ID 33/33 통과. 단위 시험 320개 통과 |
| Python 전체 도구 시험 | 1,924개 실행, 실패·오류 0, 건너뜀 6개 |
| 실행기·정적·명세 시험 | 커밋·푸시 없는 실행기 시험 31개, 코어 정적 검사 13/13, 명세 기계 검사 47/47·존재 검사 72/72 통과 |
| Compose 단위 시험과 기관 원장 | Compose 41개 실행, 실패·오류 0, 건너뜀 1개. 기관 원장 검사 통과 |
| Rust | 워크스페이스 574개 통과·기존 무시 1개, JSON 순서 2개·시나리오 API 4개·온톨로지 4개 통과 |

재현 명령은 저장소 루트를 기준으로 한다.
작업 트리의 `target`이 심볼릭 링크인 환경에서는 전체 Python 시험의 `TMPDIR`에 시험용 디렉터리의 실제 경로를 지정했다.

```sh
python3 -m unittest tools/tests/test_daemon_secret_scan.py -v
python3 -m unittest tools/tests/test_daemon_dry_run.py -v
python3 -m unittest discover -s tools/tests -v
python3 -I tools/daemon/static_checks.py
python3 -I tools/daemon/dry_run.py --rules docs/blueprint/proposals/설계검토_결과/daemon_rules.json \
  --tasks tools/daemon/mock_tasks.json --scenario all --require-all
python3 -m unittest tools.daemon.runner_verify.tests.test_runner_verify.StaticChecks -v
python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py
```
