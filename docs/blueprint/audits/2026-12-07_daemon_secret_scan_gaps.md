# Audit 9 — 개발 데몬 비밀값 검사 공백

2026-12-07. BLUEPRINT §9.5와 09 §5의 T-OP-08 축 5 운영 기록이다.
[제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md#5-출시-완성품이-아닌-것혼동-방지).

**설계 책임자 승인 대기.** `daemon_rules.json` 변경은 탐지 패턴과 세 스캔 대상 설명에 한정된다.
원본과 JSON 구조를 대조한 뒤 O13 회귀의 규칙 파일 해시를 갱신했다.
[변경 규칙](../proposals/설계검토_결과/daemon_rules.json#L318).

| 감사 지적 | 수정 및 검증 |
|---|---|
| JSON 토큰, AWS secret access key, Bearer, GitHub·`sk-` 계열, 16자 미만 패스워드 | 짧거나 구두점이 있는 JSON 토큰, 한 글자 패스워드와 이스케이프를 포함한 패스워드, 짧은 Authorization Bearer, GitHub OAuth 및 `sk-` 계열을 탐지한다. 기존 AWS의 40자리 키 형식과 GitHub fine-grained·app 형식은 합성 사례로 확인했다. |
| 종전 파일당 2,000,000바이트 제한 | 임시 인덱스가 가리키는 blob을 파일별로 끝까지 읽는다. 경계에 걸친 일치, 2 MiB 뒤의 일치, 비 UTF-8 바이트 뒤의 일치, 일반 대용량 파일, 심볼릭 링크 대상과 스테이징 후 작업 파일이 사라진 경우를 로컬 Git에서 검사했다. 읽기 실패가 지속되면 인계가 차단된다. |
| 사전의 값만 검사 | 중첩된 문자열 키와 값, 문자열 키와 값으로 된 자격 대입을 검사한다. 결과·전환 신호·하트비트는 R-10으로 반송하며 중복 처리 기록에 올리지 않는다. 저널은 탐지한 키의 항목을 제거하고 탐지한 값은 가리며, 탐지 건수만 남긴다. |
| 음성 증거 | 일반 digest·체크섬, 빈 대입, 셸 변수·가림 표기, 소스 참조, 토큰 접두사만 있는 문자열을 통과시킨다. 인접 필드의 digest가 별개의 자격값 탐지를 막지 않는지도 검사했다. |

모든 자격 문자열은 실행 중 생성한 합성 값이다. 시험은 임시 Git 인덱스·객체와 모의 인계 포트를
사용했다. T-OP-09에서 Git 커밋·푸시를 수행하는 시나리오는 이번 검증 범위 밖이다.
[회귀 시험](../../../tools/tests/test_daemon_secret_scan.py) · [CLI 사전 검사](../../../tools/daemon/runner_verify/secret_scan_preflight.py).

| 실행 증거 | 관측 결과 |
|---|---|
| 비밀값 회귀 | 수정 전 초기 회귀 20개에서 하위 사례 실패 76건 재현. 수정 후 22개 통과. 사전 검사는 합성 양성 41개와 음성 32개를 확인했다. |
| [모의 데몬 시나리오](../../../tools/daemon/reports/dry_run.log) | 검사 695건 통과, 필수 시험 ID 33/33, 누락·미등록·중복 0건 |
| [모의 데몬 단위 시험](../../../tools/daemon/reports/unittest.log) | 320개 통과. 소스 내용 해시와 기준 커밋을 두 보고서에 기록했다. |
| Python 전체 도구 시험 | 1,914개 실행, 실패·오류 0, 건너뜀 6개. 보관소 구성 의존 5개와 구버전 botocore 전용 1개다. |
| 정적 검사 및 실행기 시험 | 코어 정적 검사 13/13, 커밋·푸시 없는 실행기 시험 27개, 명세 기계 검사 47/47·존재 검사 72/72 통과 |
| Rust | 워크스페이스 574개 통과·기존 무시 1개, JSON 순서 2개·시나리오 API 4개·온톨로지 4개 통과 |

재현 명령은 저장소 루트를 기준으로 한다.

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
