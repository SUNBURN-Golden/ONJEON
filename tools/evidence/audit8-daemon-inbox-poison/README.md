# Audit 8 데몬 받은편지함 격리

기준 커밋 `c4a8c3d0a0b708c7b6a92b05d30bf24b51dfe7a4`에는 Audit 6의 메시지별 예외 처리와 깨진 JSON 격리가 이미 있었다. 이 기준에서 새 회귀 시험을 먼저 실행했다. 객체가 아닌 JSON 여섯 유형은 모두 격리됐지만 파이썬의 인덱싱 오류가 유형별로 달랐다. 메시지 유형에 단독 서로게이트가 들어간 경우 `.out` 쓰기에서 `UnicodeEncodeError`가 발생해 드레인 전체가 실패했다. [Audit 6 격리 검증](../audit6-daemon-drain-poison-message/README.md).

파일 큐와 HTTP가 공유하는 진입점에서 최상위 값이 객체인지 검사한다. 객체가 아닌 값의 오류 유형은 `TypeError`이며 파일 큐의 오류 메시지는 `inbox message must be a JSON object`다. `.out`과 `RV_RESULT`는 유니코드를 JSON 이스케이프로 기록한다. 단독 서로게이트가 격리 기록 쓰기를 막거나 유니코드 줄 구분자가 `RV_RESULT`를 여러 줄로 나누는 경우를 회귀 시험에 포함했다. [실행기](../../daemon/runner_verify/daemon_main.py) · [회귀 시험](../../daemon/runner_verify/tests/test_runner_verify.py).

실제 실행기 드레인은 깨진 JSON, 잘못된 UTF-8, `null`·불리언·정수·실수·문자열·배열을 한 번에 처리한다. 시험은 각 원본의 바이트 보존, 오류 유형과 `.out` 일치, 같은 드레인의 후속 하트비트 수락(`leased` → `building`), 두 번째 드레인의 빈 결과를 확인한다. HTTP 시험은 깨진 JSON, 배열, 잘못된 봉투 순서로 오류를 받은 뒤 정상 하트비트가 수락되는 것을 확인한다. 가드 대기 봉투는 재전달 시험에서 별도로 검증한다.

## 파일명 길이 회귀

재검토에서 파일시스템의 파일명 길이 한도(`PC_NAME_MAX`)까지 채운 `.json` 파일은 원본을 열 수 있어도 `.json.out`을 쓸 때 `ENAMETOOLONG`을 일으켰다. 수정 전 실제 실행기 회귀 시험에서 드레인 전체가 이 오류로 실패했다.

이 오류가 발생하면 같은 JSON 결과를 원본 확장자만 바꾼 `.log`에 기록한 뒤 원래 이름으로 원본을 옮긴다. 회귀 시험은 바이트 길이가 한도와 같은 ASCII 파일명과 다중 바이트 파일명을 사용한다. 각각 깨진 JSON과 배열을 격리하면서 원본 바이트와 진단을 보존하고, 같은 드레인에서 다음 하트비트를 수락하며, 다음 드레인에서는 빈 결과를 반환하는 것을 검증한다.

출처 fetch 시험 파일은 기준 브랜치의 내용으로 복원했다.

## 수정 2라운드 로컬 검증

```sh
python3 -m unittest -v \
  tools.daemon.runner_verify.tests.test_runner_verify.DrainPoisonMessage \
  tools.daemon.runner_verify.tests.test_runner_verify.DrainGuardWait
python3 -m unittest discover -s tools/daemon/runner_verify/tests -v
```

| 실행 | 결과 |
|---|---|
| 받은편지함·가드 대기 회귀 | 10개 통과. [실행 로그](poison-tests.log) |
| 실행기 전체 시험 | 84개 통과. 임시 로컬 Git 원격과 루프백 HTTP 사용 |
| 공용 Python 시험 (`python3 -m unittest discover -s tools/tests -v`) | 1,836개 실행, 1,830개 통과, 6개 건너뜀. 복원한 HTTPS 응답 시간 시험 통과 |
| Rust 워크스페이스 (`ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline`) | 566개 통과, 픽스처 재생성 시험 1개 무시 |
| 규칙 엔진 JSON 순서·시나리오 API·온톨로지 실행기 Rust 시험 | 각각 2개·4개·4개 통과 |
| CI 검사기·설계 묶음 검사 | CI 검사기 21개, 설계 묶음의 기계 검사 47개와 존재 검사 72개 통과 |
| Compose 정적 시험 | 40개 통과, ShellCheck 시험 1개 건너뜀 |

공용 Python 시험에는 `ONJEON_ONTOLOGY_RUNNER`로 로컬 실행기를 지정했다. 건너뛴 시험은 로컬 원본 보관소가 필요한 5개와 구버전 botocore 전용 1개다.

이 기록은 T-OP-08 축 5의 개발 도구 운영 증거다. [09 제품 목적 대응표 §5](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md#5-출시-완성품이-아닌-것혼동-방지).
