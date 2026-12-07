# 실제 실행기 검증 도구 (T-OP-09, 가동 전)

T-OP-00의 모의 검증이 "규칙 파일대로 전이한다"까지만 증명하므로(05 §5), 같은 전이·검증 코어(`tools/daemon/core`)를 **실제 어댑터**로 돌려 05 §6의 R1~R22를 확인한다. 개발 도구다. 출시 완성품의 일부가 아니고(09 §5), 데몬도 아니며(상주 루프·스케줄러 없음), **완료가 가동 승인이 아니다**. 과제는 `T-MOCK-*`뿐이고 제품 브랜치에 쓰기·병합이 없다.

```sh
bash tools/daemon/runner_verify/run.sh --remote auto --report docs/vm_check/<날짜>/runner_verify.json \
  [--scenario R1,R5|<필수 시험 ID>] [--no-cli] [--no-userns] [--time-scale 0.05]
python3 -m unittest discover -s tools/daemon/runner_verify/tests -v
```

CI의 `runner-verify` 작업은 모든 PR과 `main`·`claude/**` 푸시에서 위 `unittest` 명령을 실행한다.
`StaticChecks.test_all_static_checks_pass`가 전체 소스·픽스처 정적 검사를 호출하며,
시나리오 시험은 리눅스에서 별도 프로세스와 임시 로컬 Git 원격을 사용한다.
[워크플로](../../../.github/workflows/runner-verify.yml).

`--remote`는 `auto`(버려지는 bare 저장소를 새로 만든다) 또는 **이 도구가 만든** 저장소의 경로다. URL과 제품 저장소는 거부한다(종료 코드 2). 실제 호스트의 보호 브랜치·단기 자격은 사람이 적용하는 설정(04 §8, 05 §4)이라 이 도구가 대신 만들지 못한다: 그 부분은 결과에 "증명하지 않은 것"으로 남는다. 하나라도 검사가 실패하거나 정적·로그 검사가 위반이면 종료 코드 1이다. 미확인은 기록되고 종료 코드를 바꾸지 않는다.

CLI는 `--rules`의 비밀값 패턴으로 합성 자격증명 corpus 29개 형식을 먼저 검사한다.
자격 이름 없는 32/64자리 hex도 양성 사례이며, `checksum`·`sha256`·`content_hash`·`tree_hash`
같은 digest 이름에 바로 대입된 값만 음성 경계로 남는다. digest가 같은 줄의 다른 필드에 있어도
그 값은 탐지한다. 비밀이 아닌 경계 값(일반 digest·checksum·짧은 값)을 탐지하는 패턴과 빈 패턴도 거부한다.
누락·잘못된 패턴·규칙 읽기 실패는 종료 코드 1이며 시나리오와 시험 원격 준비에 도달하지 않는다.
검사 결과에는 사례 이름만 출력한다. corpus·세 스캔 지점·파일 제외 회귀는
`python3 -m unittest tools/tests/test_daemon_secret_scan.py -v`로 커밋·푸시 없이 검증한다.

## 무엇이 실제이고 무엇이 아닌가

| 실제 | 대체물·한계 |
|---|---|
| 데몬 작업 하나가 별도 OS 프로세스(`daemon_main.py`). fault 지점에서 **SIGKILL**로 스스로 죽는다(finally·flush 없음) | 데몬이 아니라 한 번에 한 작업을 하는 프로세스다. 전원 차단은 시험하지 않았다 |
| 상태 저장소: 파일 하나, flock + 임시 파일 fsync + rename + 디렉터리 fsync. 동시 프로세스는 같은 잠금을 쓴다 | 하드웨어까지 쓰기 순서가 지켜지는지는 확인하지 못했다 |
| 빌더 프로세스: 자기 세션·프로세스 그룹, 실제 SIGTERM/SIGKILL, 실제 작업 트리 쓰기 | **스크립트 프로세스(`standin.py`)이지 벤더 CLI가 아니다.** claude CLI 하나만 시험 프록시에 붙여 R6·R7·R10·R9(변형)에서 실제로 돌렸다 |
| git: 실제 worktree, 임시 인덱스의 `git add -A` + `git write-tree`(트리 해시는 이 한 곳), `commit-tree`, 실제 push | 원격이 로컬 bare 저장소다 |
| 원격: 보호 브랜치(main·release/*), `task/T-MOCK-*`만 쓰기 가능, hook이 임대별 단기 자격(발급·회수·만료·범위)과 빌더의 현재 활성·미만료 리스를 푸시 시점에 검사하고 모든 결정을 `rv/push_log.jsonl`에 남긴다 | 실제 Git 호스트의 설정·토큰 발급 API·거부 응답 형식은 아니다 |
| 전달 경로: 파일 큐(임시 파일 + rename), 로컬 HTTP. 드레인은 깨진 JSON·잘못된 UTF-8·최상위 값이 객체가 아닌 JSON을 포함한 실패 메시지의 원본을 `daemon_done/`으로 옮기고 `ok: false`를 기록한 뒤 다음 전달을 계속한다 | 네트워크 지연·재정렬은 없다 |
| 정지 확인: `/proc/<pid>/fd`·`fdinfo`로 쓰기 핸들 검사(이 호스트에 lsof 없음), mtime, tree OID 두 번 | |
| 가득 찬 디스크: user namespace의 64 KiB tmpfs를 git 객체 디렉터리로 | 저장소 전체가 찬 경우의 다른 실패 지점은 보지 않았다 |
| 시계: 실제 시각 + offset 파일. 리스 TTL·grace는 offset을 올려 지나가게 하고 `sleep`은 `--time-scale` 비율만 실제로 기다린다. hook의 리스 검사도 같은 offset을 읽고 자격 증명 자체의 TTL은 실제 시각으로 검사한다 | 이동한 총량은 보고서 `environment`에 적는다. `--time-scale 1`이면 모두 실제로 기다린다 |

파일 큐와 HTTP는 최상위 JSON 객체를 요구한다. 드레인은 `daemon_done/`에 결과를
`<이름>.json.out`으로 기록한다. 이 경로가 파일시스템 길이 한도를 넘으면 확장자를 바꾼
`<이름>.log`에 같은 JSON 결과를 기록한다. 원본은 이름과 내용을 보존한다. 결과 파일과
`RV_RESULT`는 유니코드를 JSON 이스케이프로 기록해 단독 서로게이트와 유니코드 줄 구분자가
있어도 파일 기록과 한 줄 결과 파싱이 가능하다. [Audit 8 증거](../../evidence/audit8-daemon-inbox-poison/README.md).

빌더 쓰기 자격의 원격 등록에는 데몬 상태·시계 파일의 절대 경로가 포함된다.
hook은 원자적으로 저장된 현재 리스를 읽어 자격의 `lease_id`가 같고 `status=active`이며
`now < expires_at`일 때만 허용한다. 따라서 자격 TTL 7,200초가 리스 TTL 3,600초보다
길어도 tick·재시작·회수 없이 리스 만료 시점부터 빌더 푸시를 거부한다. 하트비트가
리스를 갱신하면 현재 만료 시각을 따르며 자격 자체의 TTL도 계속 적용한다.
리스 바인딩·상태가 없거나 읽을 수 없으면 거부하고, 아직 생성되지 않은 offset 파일은
데몬의 `ClockFile`과 같이 0으로 해석한다. 만료된 활성 리스에는 새 빌더 자격도 발급하지 않는다.
데몬의 `preserve_credential`은 인계·만료 후 변경사항 보존용 별도 권한으로,
기존 자격 만료·회수·과제 범위 검사를 유지한다.
로컬 회귀와 수정 전 재현은 [Audit 6 증거](../../evidence/audit6-daemon-credential-ttl-vs-lease/README.md)에 있다.

`push_requested`를 받은 코어는 리스에서 브랜치를 읽고 `via`를 `daemon`으로 설정한다.
`PushRemote.execute`는 SHA가 40자리 소문자 16진수인지 검사하고, 코어가 설정한 브랜치와
리스 ID를 저장소의 현재 리스 기록과 대조한다. 일치하는 빌더 쓰기 자격을 조회한 뒤
저장소에서 읽은 브랜치로 refspec을 만들고 `--` 뒤에 전달한다. 내부 발송 값이 같은 작업의 다른 시도
브랜치를 가리켜도 자격 조회와 Git 실행 전에 거부한다. [Audit 8 증거](../../evidence/audit8-daemon-fenced-write-binding/README.md).

## 구성

| 파일 | 내용 |
|---|---|
| `adapters.py` | 코어 포트의 실제 구현: `FileStore`, `ShiftedClock`, `ProcessFaults`(SIGKILL), `RemoteCredentials`, `GroupProcessControl`, `FsWorktree`, `RealGit`, `FileSender`, `PushRemote`, `ProbedBuilderPool` |
| `daemon_main.py` | 데몬 작업 한 개(`grant`·`event`·`submit`·`drain`·`tick`·`restart`·`observe`·`issue-credential`·`serve`). `--die-at 지점[@건너뛸 횟수]`로 SIGKILL. 독성 메시지 격리는 `DrainPoisonMessage` 시험이 고정한다 |
| `remote.py`, `hook_pre_receive.py` | 시험 원격의 생성·거부 규칙. 표식 파일이 없는 저장소·URL·제품 저장소는 거부 |
| `standin.py` | `T-MOCK-*` 전용 스크립트 빌더(쓰기 루프, SIGTERM 무시, 하트비트, 봉투, 푸시, 다른 세션의 자식) |
| `proxy.py`, `cli_probe.py` | 시험 프록시(429·5xx·401·정상·붙잡기)와 벤더 CLI 시험. 원문은 저장하지 않고 상태 필드만 남긴다 |
| `harness.py`, `context.py`, `report.py` | 상태 디렉터리, 데몬 프로세스 실행, 빌더 쪽 어댑터(수신 검증·작업 트리·자격·프로세스 시작), 결과 기록 |
| `scn_*.py`, `registry.py` | R1~R22 시나리오와 필수 시험 ID 대응 |
| `reporting.py`, `static_checks.py`, `cli.py`, `run.sh` | 결과 파일, 정적·로그 검사, 진입점 |
| `fixtures/` | 시험 전용(`origin=fixture`, `fixture_only=true`): 모의 빌더 둘, 확인표의 CLI 목록 |

## 결과 파일 (`docs/vm_check/<날짜>/`)

`runner_verify.json`(전체), `runner_verify.log`(검사마다 기대·실제를 줄이지 않고), `RESULTS.md`(R별 표·실패·미확인·증명하지 않은 것), `exit_code_table.md`(05 §1b 채움), `summary.json`(05 §2 형식, 확인하지 않은 칸은 "미확인"), `static_checks.log`, `unittest.log`.

`runner_verify.json`의 `target`과 두 생성 로그는 수집 시작 시 HEAD와 `tree_hash`를 기록한다. 해시에는 공유 코어와 실행기 검증의 Python·JSON·셸 파일, 데몬 패키지 초기화와 공용 모의 어댑터, 실행 시 선택한 규칙·과제 파일이 포함된다. 시나리오 실행 전후 해시가 다르면 보고서 생성을 중단한다.

회귀 시험은 현재 해시를 다시 계산하고 게시된 JSON과 두 로그를 줄 단위로 대조한다. 이어 실제 진입점을 실행해 R1~R22의 검사 이름·상태·기대·실제와 정적·로그 검사 전체를 다시 대조한다. 재실행 비교는 시각, 커밋·임대 ID, 반복 횟수와 R3·R11의 반복 쓰기 결과가 포함된 트리 OID를 치환하고, 고정된 파일로 만든 트리 OID는 그대로 대조한다. R9에서는 빌더가 기한 전에 하트비트를 한 건 남기도록 동기화하고, 강제 종료 후 해당 봉투의 거부 응답 전체를 비교한다. 2026-10-16 보관 기록은 게시 시점 Git 소스의 SHA-256과 당시 실행기 JSON·로그 다섯 개의 SHA-256을 기록한다. 시험은 Git 이력에서 이 해시를 재계산하고 보관본과 대조한다. 보관 실행 중에 계산한 소스 해시는 남아 있지 않다. 당시 도구 unittest 로그는 305개 시험 중 이름이 표시된 행 21개가 남은 발췌본이다. [출처 매니페스트](../../evidence/T-OP-09/audit9/archive-2026-10-16.json) · [당시 도구 unittest 로그](../../../docs/vm_check/2026-10-16/unittest_tools_tests.log)

현재 로컬 증거를 다시 만들려면 아래 명령을 실행하고 `runner_verify.json`, `runner_verify.log`, `static_checks.log`를 [Audit 9 증거 경로](../../evidence/T-OP-09/audit9/)에 복사한다. `--no-cli`는 버전 확인을 포함한 벤더 CLI 실행을 생략하고, `--no-userns`는 R15의 가득 찬 디스크용 제한 마운트만 명시적으로 생략한다. 생략한 관찰은 미확인으로 기록한다. 별도 시나리오 회귀는 기본 옵션으로 호스트가 지원하는 경로를 계속 검사한다.

```sh
bash tools/daemon/runner_verify/run.sh --remote auto --no-cli --no-userns \
  --report target/runner-audit9/runner_verify.json
```

현재 도구 unittest 로그는 `tools/tests` 전체의 상세 출력과 종료 코드를 담는다. 수집 시점 HEAD와 Git 추적 파일 및 무시 규칙이 적용되지 않은 새 파일의 작업 트리 SHA-256을 기록한다. 해시 범위에는 설계 문서와 과거 증거 픽스처가 포함되며, 수집하는 로그 자체는 제외한다. 수집기는 작업 트리 입력과 HEAD가 실행 중에 바뀌면 실패한다. 회귀 시험은 입력 해시를 다시 계산하고 전체 모음을 재실행한 로그를 경과 시간을 제외하고 비교한다. [도구 unittest 로그](../../evidence/T-OP-09/audit9/unittest_tools_tests.log)

가상 환경과 Cargo 의존성을 준비한다. 다른 소스·문서·증거 갱신을 마친 후 아래 명령을 실행하고 성공한 수집 파일을 Audit 9 증거 경로에 복사한다. [로컬 시험 안내](../../../README.md#로컬-시험)

```sh
target/test-venv/bin/python -I tools/ci/capture_tools_unittest.py \
  > target/runner-audit9/unittest_tools_tests.log
```

검사 결과는 `PASS`, `FAIL`, `UNCONFIRMED`(측정하지 못한 사유 기록), `GAP`(명세와 관찰의 차이)으로 기록한다.
시나리오는 실패한 검사가 하나라도 있으면 `FAIL`, 모든 검사가 통과하면 `PASS`, 검사가 없거나 모두 미확인이면 `UNCONFIRMED`다.
그 밖에는 `PARTIAL`이며, `GAP`만 있는 경우에도 `PARTIAL`이다. `GAP` 자체는 종료 코드를 바꾸지 않는다.
05 §6의 규칙대로 어느 장치에도 "검증됨"을 쓰지 않는다. [Audit 7 R1 보고서 회귀 증거](../../evidence/audit7-daemon-report-gap-status/README.md).

## T-OP-00 정적 검사와의 관계 (T-OP-00b에서 해결됨)

이 도구는 프로세스·git·시계·HTTP가 본질이라 T-OP-00 데몬 코어의 정적 검사(`tools/daemon/static_checks.py`)와 증거 해시(`tools/tests/test_daemon_dry_run.py`, `tools/daemon/README.md`의 해시 명령)를 통과할 수 없다. T-OP-00b(커밋 `1daa4d1`)가 `runner_verify/`를 그 두 검사의 대상에서 뺐다. 이 도구는 자체 `static_checks.py`와 `docs/vm_check/<날짜>/static_checks.log`로 따로 검사한다. 확인: `docs/vm_check/<날짜>/unittest_T-OP-00.log`(T-OP-00 시험, `runner_verify/`가 있는 작업 트리에서 통과).
