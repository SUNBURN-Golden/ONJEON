# Audit 8 데몬 쓰기 요청의 리스 바인딩

기준 커밋 `360e996ef06f4312a2743ebbe5bc07258b5df44c` 위에서 검증했다.

코어는 푸시 요청을 처리하는 트랜잭션에서 대상 브랜치를 현재 리스 기록으로부터 가져온다. 푸시와 PR 갱신 모두 `via`를 `daemon`으로 설정한다. 이 두 값을 담아 보낸 이전 형식의 푸시도 같은 리스 브랜치로 발송한다. 외부에서 관측된 직접 푸시는 `fence_violation` 신고로 처리한다. [코어](../../daemon/core/fencing.py) · [M28](../../daemon/scenarios.py).

푸시 SHA는 기존 Git ID 형식인 40자리 소문자 16진수 전체여야 한다. 잘못된 SHA와 누락된 리스 브랜치는 R-13으로 거부하고 중복 처리 키를 점유하지 않는다. 발송 잠금 안에서 리스와 내부 요청을 다시 검사한다. 어댑터는 현재 리스에 저장된 브랜치로 refspec을 만들고 `--` 뒤에 전달한다. [실행기 어댑터](../../daemon/runner_verify/adapters.py).

`daemon_rules.json`을 기준 커밋과 구조적으로 비교했다. 푸시·PR 갱신의 입력 목록과 fenced-write 설명만 바뀐 것을 확인한 뒤 O13 시험 픽스처의 파일 해시를 갱신했다.

## 회귀 시험

구현 변경 전 새 푸시·PR 갱신 시험 두 메서드의 세부 사례 16개가 모두 실패했다. 수정 후에는 `branch`·`via`가 생략되거나 임의 값으로 채워져도 데몬이 리스 브랜치와 `via="daemon"`을 사용했다. `PushRefspecFencing`은 SHA 형식·수정 재전송·리스 브랜치 누락·발송 직전 재검사를 포함한다. `PushRefspecAdapter`는 받은편지함, 코어, `FileStore`, 실행기 어댑터를 거쳐 만들어진 Git 인자 벡터를 spy로 확인한다. [회귀 시험](../../tests/test_daemon_dry_run.py).

```sh
python3 -m unittest -v tools.tests.test_daemon_dry_run.PushRefspecFencing \
  tools.tests.test_daemon_dry_run.PushRefspecAdapter \
  tools.tests.test_daemon_dry_run.FencedWriteDedup \
  tools.tests.test_daemon_dry_run.FencedWriteIdentityTypes
python3 -I tools/daemon/dry_run.py --rules docs/blueprint/proposals/설계검토_결과/daemon_rules.json \
  --tasks tools/daemon/mock_tasks.json --scenario all --require-all
```

## 로컬 검증 결과

| 실행 | 결과 |
|---|---|
| 위 펜싱·어댑터 회귀 | 33개 통과 |
| `python3 -m unittest -v tools.tests.test_daemon_dry_run` | 320개 통과. [실행 로그](../../daemon/reports/unittest.log) |
| T-OP-00 전체 모의 시나리오 | 검사 695건 통과, 필수 시험 ID 33/33. [실행 로그](../../daemon/reports/dry_run.log) |
| `python3 -m unittest discover -s tools/tests -v` | 1,836개 실행, 1,830개 통과, 6개 skip |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 81개 통과. 임시 로컬 Git 원격과 스크립트 빌더 사용 |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | 566개 통과, 픽스처 재생성 시험 1개 ignored |
| 규칙 엔진 JSON 순서·시나리오 API·온톨로지 실행기 Rust 시험 | 각각 2개·4개·4개 통과 |
| 코어 정적 검사·설계 묶음 검사 | 코어 13/13, 명세 기계 검사 47/47 및 존재 검사 72/72 |
| `cargo fmt`·`cargo clippy`·기관 원장·어휘·검증 자료·온톨로지·BLUEPRINT·워크플로 검사 | 종료 0 |
| Compose 로컬 시험 및 정적 스모크 | 40개 통과, ShellCheck 1개 skip. Docker 부재로 실제 기동은 생략 |

전체 Python 시험에서는 원본 보관소가 필요한 5개와 구버전 botocore를 대상으로 하는 1개를 건너뛰었다. 새 펜싱 회귀는 모두 실행했다.

이 기록은 T-OP-08 축 5의 개발 도구 검증에 해당한다. [09 제품 목적 대응표 §5](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md#5-출시-완성품이-아닌-것혼동-방지).
