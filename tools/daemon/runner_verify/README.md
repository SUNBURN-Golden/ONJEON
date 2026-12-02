# 실제 실행기 검증 도구 (T-OP-09, 가동 전)

T-OP-00의 모의 검증이 "규칙 파일대로 전이한다"까지만 증명하므로(05 §5), 같은 전이·검증 코어(`tools/daemon/core`)를 **실제 어댑터**로 돌려 05 §6의 R1~R22를 확인한다. 개발 도구다. 출시 완성품의 일부가 아니고(09 §5), 데몬도 아니며(상주 루프·스케줄러 없음), **완료가 가동 승인이 아니다**. 과제는 `T-MOCK-*`뿐이고 제품 브랜치에 쓰기·병합이 없다.

```sh
bash tools/daemon/runner_verify/run.sh --remote auto --report docs/vm_check/<날짜>/runner_verify.json \
  [--scenario R1,R5|<필수 시험 ID>] [--no-cli] [--time-scale 0.05]
python3 -m unittest discover -s tools/daemon/runner_verify/tests -v
```

CI의 `runner-verify` 작업은 모든 PR과 `main`·`claude/**` 푸시에서 위 `unittest` 명령을 실행한다.
`StaticChecks.test_all_static_checks_pass`가 전체 소스·픽스처 정적 검사를 호출하며,
시나리오 시험은 리눅스에서 별도 프로세스와 임시 로컬 Git 원격을 사용한다.
[워크플로](../../../.github/workflows/runner-verify.yml).

`--remote`는 `auto`(버려지는 bare 저장소를 새로 만든다) 또는 **이 도구가 만든** 저장소의 경로다. URL과 제품 저장소는 거부한다(종료 코드 2). 실제 호스트의 보호 브랜치·단기 자격은 사람이 적용하는 설정(04 §8, 05 §4)이라 이 도구가 대신 만들지 못한다: 그 부분은 결과에 "증명하지 않은 것"으로 남는다. 하나라도 검사가 실패하거나 정적·로그 검사가 위반이면 종료 코드 1이다. 미확인은 기록되고 종료 코드를 바꾸지 않는다.

CLI는 `--rules`의 비밀값 패턴으로 합성 자격증명 사례 48개를 먼저 검사한다.
자격 이름 없는 32/64자리 hex도 양성 사례이며, `checksum`·`sha256`·`content_hash`·`tree_hash`
같은 digest 이름에 바로 대입된 값만 음성 경계로 남는다. digest가 같은 줄의 다른 필드에 있어도
그 값은 탐지한다. 따옴표로 감싼 자격 대입은 점(`.`)이 포함된 값(Twilio SendGrid `SG.` 형식 및 일반 점 포함 키)을 탐지하며,
따옴표 없는 코드 속성 접근(`token = self.credentials.token(...)`)과 짧은 값은 제외한다.
비밀이 아닌 경계 값(일반 digest·checksum·짧은 값·40자리 경로 스템을 가진 결과 경로)을 탐지하는 패턴과 빈 패턴도 거부한다.
누락·잘못된 패턴·규칙 읽기 실패는 종료 코드 1이며 시나리오와 시험 원격 준비에 도달하지 않는다.
40자리 비hex 단독 AWS 키 모양은 대소문자 혼합뿐 아니라 단일 대문자·단일 소문자·숫자+기호 조합의 단독 값과 일반 JSON 필드의 값까지 탐지하며,
상대 경로(`./`·`../`)·OpenAPI 참조(`#/`)·확장자나 하이픈/점 구분자로 이어진 경로(`src/consumer/coverage/benefitdetailmodel.json` 등)와
문서화된 5건의 문맥 한정 공개 값(`excluded_or_historical.csv` 회사명 필드, `C_life.md` `POST` 경로 템플릿, `gen.py` Dart 출력 경로, `schema_model.py` 속성 설명 괄호 문맥, `before.log`의 `sha='g'*40` 시험 로그)만 제외한다.
같은 파일이나 같은 줄의 다른 값이나 문맥 밖 단독 값은 계속 탐지한다. 자격 이름이 붙은 대입은 별도 패턴으로 검사한다.
비밀값 정적 검사는 같은 패턴을 소스·픽스처·보고서에 적용한다. 읽거나 UTF-8로 해석할 수 없는 파일은
정적 검사 위반으로 기록하고, 읽을 수 있는 파일의 검사를 계속한다. 산출물이 검사에 통과하면 이 위반을 JSON 보고서와
`static_checks.log`에 기록한 뒤 종료 코드 1을 반환한다.
CLI는 요약과 정적 검사 기록을 포함한 산출물 내용을 쓰기 전에 검사한다. 공용 검사는 JSON 문자열 리터럴의
이스케이프를 한 번 풀고 대입 문맥을 보존한다. 픽스처·보존 파일·보고서의 키나 값에 문자열로 담긴 대입도 검사한다.
보고서에서 비밀값이 탐지되면 보고서 파일 대신
검사를 통과한 `static_checks.log`만 쓰고 종료 코드 1을 반환한다. 정적 검사 기록에서 비밀값이 탐지되면 stderr에 고정 문구만 남긴다.
보존 검사는 임시 인덱스가 만든 Git 트리의 blob을 하나씩 끝까지 읽는다. 심볼릭 링크는 트리에 저장된 대상 경로 문자열을 검사한다.
UTF-16·UTF-32 BOM이 있는 blob은 해당 인코딩으로 엄격하게 해석한다. BOM이 없는 blob은 UTF-8로 검사한 뒤
바이트 정렬에 맞는 ASCII 구간이 있으면 UTF-16·UTF-32의 해당 바이트 순서로도 검사한다. BOM이 없는 blob의 잘못된 바이트는 대체 문자로 표시한다.
Git 경로는 바이트로 읽고, 읽기·디코딩 오류·시간 초과나 종료 코드 0에서의 stderr 경고(읽을 수 없는 디렉터리 등; `git add -A`에서는 `core.safecrlf=false`로 무해한 줄바꿈 경고만 억제)는 모두 닫힌 실패로 인계 단계 재시도를 적용한다. 커밋은 검사한 트리 OID와 일치할 때만 만든다.
정지 확인·커밋 전·푸시 전 모두 대체 객체 없이(`GIT_NO_REPLACE_OBJECTS=1`) 대상 트리뿐 아니라 저장소의 `lease_record.base_sha` 이후 미푸시 조상 커밋(삭제된 파일, 제외 경로 커밋, 병합 부모, 고아 커밋, 커밋 헤더·메시지 포함)의 새 blob을 검사한다.
`preserve_commit`은 브랜치·`HEAD`가 이미 같은 트리·메시지의 WIP 커밋을 가리키면 ref를 맞춰 재사용해 ref 갱신 뒤 시간 초과 재시도에서 중복 커밋을 만들지 않는다.
보존 검사는 위치와 건수를 남기고, CLI는 비밀값이 탐지된 산출물의 이름을 남긴다.
corpus·세 스캔 지점·파일 제외·미푸시 조상 커밋·재시작 복구·ref 정합성 회귀는
`python3 -m unittest tools/tests/test_daemon_secret_scan.py -v`로 임시 디렉터리 로컬 Git plumbing과 모의 푸시만으로 검증한다(원격 푸시·제품 저장소 변경 없음).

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

검사 결과는 `PASS`, `FAIL`, `UNCONFIRMED`(측정하지 못한 사유 기록), `GAP`(명세와 관찰의 차이)으로 기록한다.
시나리오는 실패한 검사가 하나라도 있으면 `FAIL`, 모든 검사가 통과하면 `PASS`, 검사가 없거나 모두 미확인이면 `UNCONFIRMED`다.
그 밖에는 `PARTIAL`이며, `GAP`만 있는 경우에도 `PARTIAL`이다. `GAP` 자체는 종료 코드를 바꾸지 않는다.
05 §6의 규칙대로 어느 장치에도 "검증됨"을 쓰지 않는다. [Audit 7 R1 보고서 회귀 증거](../../evidence/audit7-daemon-report-gap-status/README.md).

## T-OP-00 정적 검사와의 관계 (T-OP-00b에서 해결됨)

이 도구는 프로세스·git·시계·HTTP가 본질이라 T-OP-00 데몬 코어의 정적 검사(`tools/daemon/static_checks.py`)와 증거 해시(`tools/tests/test_daemon_dry_run.py`, `tools/daemon/README.md`의 해시 명령)를 통과할 수 없다. T-OP-00b(커밋 `1daa4d1`)가 `runner_verify/`를 그 두 검사의 대상에서 뺐다. 이 도구는 자체 `static_checks.py`와 `docs/vm_check/<날짜>/static_checks.log`로 따로 검사한다. 확인: `docs/vm_check/<날짜>/unittest_T-OP-00.log`(T-OP-00 시험, `runner_verify/`가 있는 작업 트리에서 통과).
