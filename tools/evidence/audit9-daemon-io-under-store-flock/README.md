# Audit 9 데몬 저장소 잠금 범위

노드 `audit9-daemon-io-under-store-flock` · 최초 기준 커밋 `78d41003` · 수정 1차 검토 기준 `4a851267` · 수정 2차 검토 기준 `7d431905` · 수정 3차 검토 기준 `9ab9f910`.

## 수정 3차

기준 코드에서 기존 브랜치의 fast-forward 푸시를 Git `reference-transaction`의 `prepared` 단계에서 멈췄다. 리스 만료 시각을 지나게 한 뒤 훅을 재개하자 ref가 새 OID로 바뀌었다. 같은 경합의 파일 큐 결과도 `written=true`였다. [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).

수신기는 Git에 명시적으로 `prepare`를 보내고 준비 완료 응답을 기다린다. ref 잠금과 준비 훅이 끝난 뒤 최신 리스·자격을 다시 검사해 `commit` 또는 `abort`를 보낸다. 같은 회귀에서 기존 OID가 유지됐고 파일 큐와 저널에 `late_envelope_rejected`(R-11)가 기록됐다. 자격은 활성 상태였고 쓰기 완료 효과는 없었다. 준비 중 하트비트로 갱신한 리스의 푸시와 다른 과제의 하트비트도 통과했다. [수신 훅](../../daemon/runner_verify/hook_pre_receive.py) · [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).

| 실행 | 수정 3차 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -v` | 1,915개 중 1,909개 통과. 로컬 보관 원본이 필요한 5개와 구버전 botocore 전용 1개 건너뜀. 임시 경로는 심볼릭 링크를 해석한 `TMPDIR`을 사용 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 103개 통과. 준비 중 만료·갱신·취소 경합 시험은 별도로 3회 반복 통과 |
| 데몬 모의 전체 실행 `--scenario all --require-all` | 검사 695건 통과, 필수 시험 ID 33/33 |
| 코어 정적 검사와 설계 명세 검사 | 코어 13/13, 명세 기계 검사 47/47, 존재 검사 72/72 |
| `cargo test --all --locked --offline` | 574개 통과, 픽스처 재생성 시험 1개 ignored |
| 별도 Cargo 작업공간 시험 | 규칙 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 검사 40개 통과, ShellCheck 부재로 1개 건너뜀. Docker Compose 부재로 실기동 생략 |

## 수정 2차

검토 기준 `7d431905`에서 아래 네 가지 회귀를 재현했다. ref 갱신을 멈추면 푸시 과제의 첫 하트비트가 3초 안에 끝나지 않았고, 격리 자격 파일 쓰기를 멈춘 뒤 다른 과제를 취소하면 세 번째 과제의 하트비트도 3초 안에 끝나지 않았다. 수신 훅이 종료된 임대를 거부한 푸시는 파일 큐에서 `PushFailed`로 분류됐다. 중복 임대 발급은 러너 조회 실패를 반환했다. [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).

- 실제 Git ref 트랜잭션이 준비된 뒤 멈춰 있는 동안 푸시 과제의 첫 하트비트와 두 과제의 갱신 하트비트 세 번이 커밋됐다. 같은 과제의 취소는 ref 갱신 이후 커밋됐다. 별도 시험에서는 이미 만료 판단을 시작한 tick이 펜스를 획득한 뒤 최신 갱신을 읽어 리스를 유지했다. [코어](../../daemon/core/engine.py) · [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).
- 격리가 `tokens.lock`을 잡고 자격 파일 쓰기를 멈춘 동안 두 번째 과제가 임대 종료를 커밋하고 자격 파일 잠금을 기다렸다. 그동안 세 번째 과제의 하트비트 세 번이 커밋됐다. 실행기는 정리 목록의 커밋 직후 강제 종료된 뒤에도 회수 대기 중인 보존 자격의 푸시를 거부했고, 재시작 때 자격 회수를 마쳤다. [정리 작업](../../daemon/core/effects.py) · [수신 훅](../../daemon/runner_verify/hook_pre_receive.py).
- 실제 수신 훅이 발송 중 종료되거나 만료된 임대를 거부하면 파일 큐와 저널에 `late_envelope_rejected`(R-11)를 기록했다. ref와 쓰기 완료 기록은 그대로였고, 같은 종료 임대 요청을 재전달하면 중복으로 처리됐다. 활성 임대의 자격만 회수된 경우는 계속 `PushFailed`로 분류됐다. [푸시 어댑터](../../daemon/runner_verify/adapters.py) · [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).
- 러너와 Git 조회를 실패하도록 설정한 상태에서 `leased`와 `building`의 중복 발급이 조회 없이 `lease_granted_duplicate`를 기록했다. [코어](../../daemon/core/engine.py) · [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).

| 실행 | 수정 2차 결과 |
|---|---|
| `python3 -m unittest -v tools.tests.test_daemon_dry_run` | 326개 통과. [시험 로그](../../daemon/reports/unittest.log) |
| `python3 -m unittest discover -s tools/tests -v` | 1,915개 중 1,909개 통과. 로컬 보관 원본이 필요한 5개와 구버전 botocore 전용 1개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 102개 통과. 로컬 Git과 파일 저장소를 사용한 경합·재시작 회귀를 포함 |
| 데몬 모의 전체 실행 `--scenario all --require-all` | 검사 695건 통과, 필수 시험 ID 33/33. [모의 실행 로그](../../daemon/reports/dry_run.log) |
| 코어 정적 검사와 설계 명세 검사 | 코어 13/13, 명세 기계 검사 47/47, 존재 검사 72/72 |
| `cargo test --all --locked --offline` | 574개 통과, 픽스처 재생성 시험 1개 ignored |
| 별도 Cargo 작업공간 시험 | 규칙 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 검사 40개 통과, ShellCheck 부재로 1개 건너뜀. Docker Compose 부재로 실기동 생략 |

## 수정 1차

`fenced_write`는 요청 ID, 발송 intent, 전이를 먼저 커밋한다. 발송 직전 커밋된 상태로 리스와 refspec을 다시 검증한 뒤 푸시한다. 시험 원격은 업로드 후 `pre-receive`에서 확인하고 `proc-receive`에서 실제 ref를 갱신하기 전에 권한을 다시 확인한다. ref 갱신은 Git의 old OID를 조건으로 하며, 과제별 잠금과 토큰별 잠금이 갱신과 리스 변경·자격 회수를 직렬화한다. 원격 오류가 발생해도 요청 ID는 남아 같은 요청을 자동 재실행하지 않는다. [코어](../../daemon/core/engine.py) · [수신 hook](../../daemon/runner_verify/hook_pre_receive.py).

재발급을 유발할 수 있는 결과 봉투는 조회 전에 필수 필드, 리스, 중복, 만료 및 비밀값을 규칙 순서대로 검사하고 최종 트랜잭션에서 재검사한다. 임대 발급은 러너의 `--version` 결과와 Git 기준 SHA를 잠금 밖에서 수집한다. 같은 발급 요청은 그 조회 결과를 여러 규칙 평가에서 재사용하고, 상태·잠금 소유자·충돌 경로·동시 임대 수는 커밋할 트랜잭션에서 검사한다. HTTP 실행기에서 프로브 중에도 다른 요청을 처리할 수 있다. [어댑터](../../daemon/runner_verify/adapters.py) · [HTTP 실행기](../../daemon/runner_verify/daemon_main.py).

인계 격리는 intent를 먼저 커밋하고 해당 리스의 프로세스 종료, 작업 트리 쓰기 금지와 자격 회수를 수행한다. 결과는 같은 리스가 여전히 `isolate` 단계인 때에 다음 단계와 함께 커밋한다. I/O가 중단되면 완료 기록 없이 격리 단계부터 재시도할 수 있다. 인계 실행은 과제별로 직렬화된다. 재시작 시도와 정리 의도를 먼저 커밋하고 자격 회수와 쓰기 금지를 수행한다. 같은 인계 기록이 유지될 때 정리 결과와 재시작 전이를 커밋한다. 중단 시 기존 인계 단계와 시도 횟수가 남아 다음 재시작 때 정리를 다시 수행하고 한도를 평가한다. 로컬 보존 커밋과 원격 ref도 잠금 밖에서 확인한다. 확인 도중 인계가 취소되면 도착한 관측값은 상태에 반영하지 않는다. [인계 실행](../../daemon/core/handoff.py) · [재시작 조회](../../daemon/core/effects.py).

### 수정 1차 회귀 검증

기준 커밋에 새 경합 시험을 실행했을 때 두 쓰기 요청, 러너 프로브, 인계 격리에서 하트비트가 3초 안에 끝나지 않았다. 격리 실패 시 intent가 사라지는 경우도 재현했다. 수정 후에는 I/O를 차단한 동안 세 번의 하트비트가 커밋됐고, 가상 시계를 `2 × heartbeat_s`보다 많이 진행한 뒤에도 리스가 활성 상태였다. 이 검사는 같은 저장소를 공유하는 별개의 어댑터·프로세스와 단일 HTTP 서버의 동시 요청을 포함한다. [코어 회귀](../../tests/test_daemon_dry_run.py) · [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).

- 실제 `restart()`를 격리 단계에서 시작해 자격 회수와 작업 트리 쓰기 금지를 각각 멈췄다. 두 구간에서 다른 과제의 하트비트가 각각 세 번 커밋돼 리스가 활성 상태를 유지했다. 정리 중 취소된 인계는 완료 효과와 다음 단계를 기록하지 않았다. 중단된 재시작은 다음 호출에서 정리를 재시도했다. [코어 회귀](../../tests/test_daemon_dry_run.py).
- 로컬 Git의 `pre-receive` 승인 뒤 리스를 종료·교체·만료시키거나 자격을 회수했다. 네 푸시 모두 `ref_commit`에서 거부됐고 ref가 그대로였다. Git ref 트랜잭션이 이미 시작됐을 때는 같은 과제의 취소가 ref 갱신 뒤에 커밋됐고 다른 과제의 하트비트는 갱신 전에 커밋됐다. 원자적 푸시에서 강제 갱신을 거부하면 두 ref가 모두 유지됐다. [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).
- PR 업데이트 스텁은 적용 성공을 기록하지 않는다. 발송 중 취소가 커밋된 요청은 R-11과 `written=false`를 반환한다. 러너와 Git을 실패하도록 설정한 파일 큐에서 교체 전 리스의 `failed_tests`는 두 조회를 호출하지 않고 `late_envelope_rejected`(R-11)로 보관됐다. [코어 회귀](../../tests/test_daemon_dry_run.py) · [실행기 회귀](../../daemon/runner_verify/tests/test_runner_verify.py).

| 실행 | 수정 1차 결과 |
|---|---|
| `python3 -m unittest -v tools.tests.test_daemon_dry_run` | 326개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,915개 중 1,909개 통과. 로컬 보관 원본이 필요한 5개와 구버전 botocore 전용 1개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 95개 통과 |
| 데몬 모의 전체 실행 `--scenario all --require-all` | 검사 695건 통과, 필수 시험 ID 33/33 |
| 코어 정적 검사와 설계 명세 검사 | 코어 13/13, 명세 기계 검사 47/47, 존재 검사 72/72 |
| `cargo test --all --locked --offline` | 574개 통과, 픽스처 재생성 시험 1개 ignored |
| 별도 Cargo 작업공간 시험 | 규칙 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과 |
| CI 검사기 및 Compose 정적 스모크 | CI 검사기 21개 통과. Compose 40개 통과, ShellCheck 1개 건너뜀. Docker 부재로 실제 기동은 생략 |

이 기록은 T-OP-08 축 5의 개발 도구 검증에 해당한다. [09 제품 목적 대응표 §5](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md#5-출시-완성품이-아닌-것혼동-방지).
