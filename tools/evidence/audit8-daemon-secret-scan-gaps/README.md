# Audit 8 데몬 비밀값 검사

[09 제품 목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 T-OP-08 축 5에 해당하는 개발 도구 검증 기록이다.
[Audit 9 검증](../../../docs/blueprint/audits/2026-12-07_daemon_secret_scan_gaps.md)과 함께 T-OP-09의 보존 인계를 다룬다.

## 보존과 재시도

- 정지 확인에서 두 번 계산한 트리 OID가 일치하면 해당 Git blob을 끝까지 읽는다. [회귀 시험](../../tests/test_daemon_secret_scan.py)은 종전 2,000,000바이트 경계에 걸치거나 그 뒤에 있는 값과 [합성 사례](../../daemon/runner_verify/secret_scan_preflight.py)의 AWS·GitHub·JSON·PGP 패턴을 검사한다.
- 인계는 검사한 트리와 부모 커밋을 사용한다. 읽기 오류가 계속되면 해당 단계의 재시도 한도를 소진한 뒤 푸시 없이 `handoff_blocked`에 머문다. 재시작 후에는 기록하거나 복구한 커밋의 트리와 미푸시 이력을 푸시 전에 다시 검사한다.
- 로컬 브랜치 또는 `HEAD` 갱신 직후 시간 초과를 주입했을 때 재시도에서 WIP 커밋이 중복 생성되는 문제를 재현했다. [Git 어댑터](../../daemon/runner_verify/adapters.py)는 브랜치 끝의 트리와 임대 정보가 담긴 커밋 메시지가 일치하고, 그 커밋이 검사한 부모 자체이거나 그 부모만을 둔 직계 자식이면 재사용한다. 같은 트리라도 임대가 바뀌면 새 커밋을 만든다.

## 재현

저장소 루트에서 실행한다. 비밀값 회귀는 임시 로컬 Git 저장소와 푸시 대역을 사용한다. [실행기 시험](../../daemon/runner_verify/tests/test_runner_verify.py)은 임시 로컬 원격 저장소를 사용한다.

```sh
python3 -m unittest tools.tests.test_daemon_secret_scan -v
python3 -m unittest discover -s tools/daemon/runner_verify/tests -v
python3 -I -B tools/check_tracked_secrets.py
```
