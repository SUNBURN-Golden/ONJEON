# Audit 8 R2 원장 경계 검증

기준 커밋 `2786776a020930b28851b841f773357760fac0ce`와 이 작업의 변경을 비교했다. Python 3.13, boto3 1.43.100, Rust 1.98.1을 사용했다. 비용 통제 시험은 임시 원장과 루프백 S3 스텁에서 실행했다. [감리 기록](../../../docs/blueprint/audits/2026-12-03_ledger_cap_boundary.md).

| 회귀 시험 | 관측 결과 |
|---|---|
| 일반 세션 98·99·100건 | 98건에서 예약 99·정산 100만 PUT했다. 99·100건에서는 원장 본문 GET·원장 PUT이 없었다. 99건에서 사용량은 기존 기록과 거부된 실행의 입장 한도 합계였다. |
| 체크포인트 이후 경계와 순번 경합 | 체크포인트 뒤 98건에서는 예약할 수 있었고 99건에서는 거부됐다. 경쟁자가 99번째 자리를 차지하면 먼저 읽은 실행도 갱신된 LIST 결과로 거부됐다. |
| UTC 시각 역행 | 일반 예약과 복구 세션이 원장·체크포인트에 쓰기 전에 중단됐다. 마지막 순번을 덮는 과거 체크포인트에서도 실제 원장 기록의 시각을 검사했다. 같은 초는 허용했다. 해석할 수 없는 마지막 `at`도 쓰기를 막았다. 정산이 차단되면 입장과 예약 전액을 계상하고 로컬 잠금을 해제했다. |
| 체크포인트 CLI | 합성 102건에서 체크포인트 102를 저장한 뒤 예약 103·정산 104를 기록했다. 새 읽기의 기준 순번은 102이며 이후 기록은 두 건이었다. |

기준 구현을 `git show`로 가져와 메모리의 `r2_budget` 모듈로 로드한 뒤 두 자리 경계·경합 및 시각 회귀 일곱 개를 실행했다. 일곱 개 모두 기존 동작을 검출했다. 회귀 실패 9개에는 하위 시험 실패가 포함되며 오류와 건너뜀은 없었다. 시험은 [원장 경계](../../tests/test_r2_budget.py)와 [체크포인트 및 시각](../../tests/test_r2_checkpoint.py)에 있다.

| 실행 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p 'test_r2*.py' -v` | 165개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,898개 실행, 1,892개 통과, 기존 건너뜀 6개 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `cargo test --all --locked --offline` | 568개 통과, 기존 무시 1개 |
| `cargo test --locked --offline` (order-tests, scenario-api, 온톨로지 실행기) | 각각 2·4·4개 통과 |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 41개 실행, 40개 통과, 건너뜀 1개 |
| `test_o13_ruling.py`, `blueprint_counts.py`, `r2_budget.py lock-rules`, `cargo fmt --all -- --check`, `git diff --check` | 통과 |

Docker가 없는 환경에서 Compose 런타임 스모크는 실행하지 못했다. 실제 R2와 O17 대량 수집은 별도 운영 검증 범위다. [09 제품 목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md).
