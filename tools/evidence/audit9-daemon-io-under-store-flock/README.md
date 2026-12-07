# Audit 9 데몬 저장소 잠금 범위

노드 `audit9-daemon-io-under-store-flock` · 기준 커밋 `78d41003`.

`fenced_write`는 요청 ID, 발송 intent, 전이를 먼저 커밋한다. 발송 직전 커밋된 상태로 리스와 refspec을 다시 검증한 뒤 푸시한다. 시험 원격의 수신 hook은 업로드 중 리스가 교체·종료·만료되거나 브랜치가 바뀌면 푸시를 거부한다. 원격 오류가 발생해도 요청 ID는 남아 같은 요청을 자동 재실행하지 않는다. [코어](../../daemon/core/engine.py) · [수신 hook](../../daemon/runner_verify/hook_pre_receive.py).

임대 발급은 러너의 `--version` 결과와 Git 기준 SHA를 잠금 밖에서 수집한다. 같은 발급 요청은 그 조회 결과를 여러 규칙 평가에서 재사용하고, 상태·잠금 소유자·충돌 경로·동시 임대 수는 커밋할 트랜잭션에서 검사한다. HTTP 실행기에서 프로브 중에도 다른 요청을 처리할 수 있다. [어댑터](../../daemon/runner_verify/adapters.py) · [HTTP 실행기](../../daemon/runner_verify/daemon_main.py).

인계 격리는 intent를 먼저 커밋하고 해당 리스의 프로세스 종료, 작업 트리 쓰기 금지와 자격 회수를 수행한다. 결과는 같은 리스가 여전히 `isolate` 단계인 때에 다음 단계와 함께 커밋한다. I/O가 중단되면 완료 기록 없이 격리 단계부터 재시도할 수 있다. 인계 실행은 과제별로 직렬화된다. 재시작 시도는 먼저 기록하고 로컬 보존 커밋과 원격 ref는 잠금 밖에서 확인한다. 조회 도중 다시 중단되면 다음 재시작 때 기록된 시도를 한도에 포함한다. 확인 도중 인계가 취소되면 도착한 관측값은 상태에 반영하지 않는다. [인계 실행](../../daemon/core/handoff.py) · [재시작 조회](../../daemon/core/effects.py).

## 회귀 검증

기준 커밋에 새 경합 시험을 실행했을 때 두 쓰기 요청, 러너 프로브, 인계 격리에서 하트비트가 3초 안에 끝나지 않았다. 격리 실패 시 intent가 사라지는 경우도 재현했다. 수정 후에는 I/O를 차단한 동안 세 번의 하트비트가 커밋됐고, 가상 시계를 `2 × heartbeat_s`보다 많이 진행한 뒤에도 리스가 활성 상태였다. 이 검사는 같은 저장소를 공유하는 별개의 어댑터·프로세스와 단일 HTTP 서버의 동시 요청을 포함한다. [코어 회귀](../../tests/test_daemon_dry_run.py) · [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).

로컬 Git 원격은 어댑터가 자격을 읽은 뒤 리스를 교체·종료·만료하거나 브랜치를 바꾼 네 경우의 푸시를 거부했고 ref는 그대로였다. 격리 도중 취소된 인계의 성공 기록과 단계 갱신이 없었고, 이전 리스에 대한 격리는 교체 리스의 프로세스·자격을 건드리지 않았다. 테스트의 PR 갱신은 실행기 스텁으로 호출 경합과 중복 방지를 확인했다. 원격 검증 시점은 로컬 Git의 `pre-receive` 훅이다.

| 실행 | 결과 |
|---|---|
| `python3 -m unittest -v tools.tests.test_daemon_dry_run` | 322개 통과. [시험 로그](../../daemon/reports/unittest.log) |
| `python3 -m unittest discover -s tools/tests -v` | 1,911개 중 1,905개 통과. 로컬 보관 원본이 필요한 5개와 구버전 botocore 전용 1개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 89개 통과 |
| 데몬 모의 전체 실행 `--scenario all --require-all` | 검사 695건 통과, 필수 시험 ID 33/33. [모의 실행 로그](../../daemon/reports/dry_run.log) |
| 코어 정적 검사와 설계 명세 검사 | 코어 13/13, 명세 기계 검사 47/47, 존재 검사 72/72 |
| `cargo test --all --locked --offline` | 574개 통과, 픽스처 재생성 시험 1개 ignored |
| 별도 Cargo 작업공간 시험 | 규칙 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과 |
| CI 검사기 및 Compose 정적 스모크 | CI 검사기 21개 통과. Compose 40개 통과, ShellCheck 1개 건너뜀. Docker 부재로 실제 기동은 생략 |

이 기록은 T-OP-08 축 5의 개발 도구 검증에 해당한다. [09 제품 목적 대응표 §5](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md#5-출시-완성품이-아닌-것혼동-방지).
