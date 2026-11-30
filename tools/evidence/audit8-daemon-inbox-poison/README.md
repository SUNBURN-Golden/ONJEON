# Audit 8 데몬 받은편지함 격리

기준 커밋 `c4a8c3d0a0b708c7b6a92b05d30bf24b51dfe7a4`에는 Audit 6의 메시지별 예외 처리와 깨진 JSON 격리가 이미 있었다. 이 기준에서 새 회귀 시험을 먼저 실행했다. 객체가 아닌 JSON 여섯 유형은 모두 격리됐지만 파이썬의 인덱싱 오류가 유형별로 달랐다. 메시지 유형에 단독 서로게이트가 들어간 경우 `.out` 쓰기에서 `UnicodeEncodeError`가 발생해 드레인 전체가 실패했다. [Audit 6 격리 검증](../audit6-daemon-drain-poison-message/README.md).

파일 큐와 HTTP가 공유하는 진입점에서 최상위 값이 객체인지 검사한다. 객체가 아닌 값의 오류 유형은 `TypeError`이며 파일 큐의 오류 메시지는 `inbox message must be a JSON object`다. `.out`과 `RV_RESULT`는 유니코드를 JSON 이스케이프로 기록한다. 단독 서로게이트가 격리 기록 쓰기를 막거나 유니코드 줄 구분자가 `RV_RESULT`를 여러 줄로 나누는 경우를 회귀 시험에 포함했다. [실행기](../../daemon/runner_verify/daemon_main.py) · [회귀 시험](../../daemon/runner_verify/tests/test_runner_verify.py).

실제 실행기 드레인은 깨진 JSON, 잘못된 UTF-8, `null`·불리언·정수·실수·문자열·배열을 한 번에 처리한다. 시험은 각 원본의 바이트 보존, 오류 유형과 `.out` 일치, 같은 드레인의 후속 하트비트 수락(`leased` → `building`), 두 번째 드레인의 빈 결과를 확인한다. HTTP 시험은 깨진 JSON, 배열, 잘못된 봉투 순서로 오류를 받은 뒤 정상 하트비트가 수락되는 것을 확인한다. 가드 대기 봉투는 재전달 시험에서 별도로 검증한다.

## 로컬 검증

```sh
python3 -m unittest -v \
  tools.daemon.runner_verify.tests.test_runner_verify.DrainPoisonMessage \
  tools.daemon.runner_verify.tests.test_runner_verify.DrainGuardWait
python3 -m unittest discover -s tools/daemon/runner_verify/tests -v
```

| 실행 | 결과 |
|---|---|
| 받은편지함·가드 대기 회귀 | 9개 통과. [실행 로그](poison-tests.log) |
| 실행기 전체 시험 | 83개 통과. 임시 로컬 Git 원격과 루프백 HTTP 사용 |
| 공용 Python 시험 (`python3 -m unittest discover -s tools/tests -v`) | 1,836개 실행, 1,830개 통과, 6개 skip |
| Rust 워크스페이스 (`ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline`) | 566개 통과, 픽스처 재생성 시험 1개 ignored |
| 규칙 엔진 JSON 순서·시나리오 API·온톨로지 실행기 Rust 시험 | 각각 2개·4개·4개 통과 |
| T-OP-00 전체 모의 시나리오 및 코어 정적 검사 | 시나리오 검사 695건 통과, 필수 시험 ID 33/33, 정적 검사 13/13 |
| 설계 묶음 검사 | 기계 검사 47/47, 존재 검사 72/72 |
| 그 밖의 로컬 검사 | Rust `fmt`·`clippy`, 기관 원장·어휘·검증 자료·온톨로지·BLUEPRINT·워크플로 검사 통과. 디자인 토큰 시험 5개 통과 |
| Compose 정적 스모크 | 40개 통과, ShellCheck 시험 1개 skip. Docker 부재로 실제 기동 생략 |

첫 공용 Python 실행에서는 작업 트리 내부로 지정한 `TMPDIR` 때문에 온톨로지 임시 파일 격리 시험 3개가 실패했다. 기본 임시 경로에서 전체를 재실행한 결과를 표에 기록했다. 기존 skip 6개는 원본 보관소 환경이 필요한 시험 5개와 구버전 botocore 전용 시험 1개다.

## 수정 1라운드

감리 재실행에서 HTTPS 연속 스트리밍 시험의 `cmd_detect` 전체 시간이 10.025초로, 시험 상한 3.5초를 넘었다. 기존 타이머는 fetch 작업자 종료 뒤 보고서 생성 시간까지 쟀다. 로컬에서 `report`만 4초 지연시키자 기존 시험은 5.505초로 실패했고 수정한 시험은 통과했다.

단위 시험은 모든 시도가 단일 작업자 호출에 전달되고 그 호출의 1.5초 시간 초과가 `deadline_exceeded`로 변환되는지 확인한다. 루프백 HTTPS 시험은 리다이렉트와 연속 스트리밍 요청, `fetch_failed` 보고, 다운로드·보관소 미생성을 확인한다. 테스트에서 작업자 호출의 `timeout` 인수만 제거하면 스트리밍 응답이 완료되어 `changed`가 되고 회귀 시험이 실패한다. 리다이렉트와 응답 헤더 지연의 합계 및 재시도 대기도 각각 실제 작업자로 검사한다. [출처 fetch 회귀 시험](../../tests/test_verify_sources_fetch.py).

| 재실행 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -v` | 1,837개 실행, 1,831개 통과, 위와 같은 사유로 6개 skip. 온톨로지 실행기 경로는 `ONJEON_ONTOLOGY_RUNNER`에 지정했다. |
| `python3 -m unittest -v tools.tests.test_verify_sources_fetch` | 35개 통과. |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 83개 통과. 받은편지함·가드 대기 집중 재실행 9개도 통과. |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | 566개 통과, 픽스처 재생성 시험 1개 ignored. 별도 순서 보존·시나리오 API·온톨로지 실행기 Rust 시험 각각 2개·4개·4개 통과. |
| 추가 로컬 검사 | CI 검사기 21개 통과. 코드 생성 시험 156개 통과, TypeScript·Dart 도구가 필요한 2개 skip. Compose 정적 시험 40개 통과, ShellCheck 시험 1개 skip. Docker 부재로 실기동 생략. Rust `fmt`·Clippy, BLUEPRINT 수치, 09 추적 검사, 설계 묶음 검사와 필수 데몬 dry run 통과. |

이 기록은 T-OP-08 축 5의 개발 도구 운영 증거다. [09 제품 목적 대응표 §5](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md#5-출시-완성품이-아닌-것혼동-방지).
