# L0~L1 수집 계획 결정 — T-DT 작업 계약과 CRAWL-01~13의 이관

2026-12-01 ONJEON autoloop 채택 · 가역적 설계 결정

**수집·보존과 후속 문서 복원의 정본은 T-DT-01~06이다.** CRAWL-01~13의 독립 발주는 종료한다. 병합된 Python 도구와 픽스처 시험은 아래 과제에서 재사용한다. 소스 장애 운영 런북은 기존 운영 과제 T-OP-05가 맡는다. BLUEPRINT §0.1과 ADR-0019에 따라 작업 소유권·개별 수락 기준은 `tasks.json`, 제품 완료 증거는 09 대응표를 따른다. [BLUEPRINT](../BLUEPRINT.md) · [ADR-0019](ADR-0019-제품-완료와-작업-계약-한정-채택.md) · [작업 계약](../blueprint/proposals/설계검토_결과/tasks.json)

## 병합 현황과 과제별 대응

기준 이력 `3021a4f`에서 T-DT-01의 Rust 원본 보관 클라이언트(`services/collect`, `c915729`)와 T-DT-02의 PDF 구획·조항 복원기(`services/docproc`, `b0b6942`)는 이미 병합됐다. 상태 원장에는 병합 SHA가 있고 수락 상태·과제 증거 경로는 비어 있다. CRAWL 시리즈는 01·02·04~10의 9건이 병합됐고 03은 PARKED, 11~13은 SKIPPED다. [병합 원장](../blueprint/progress/tasks_state.json) · [Python 도구](../../tools/crawler/) · [CRAWL-09 업로더의 검증 범위](../../tools/crawler/UPLOADER.md)

| 기존 과제 | 정본 과제 | 인수할 요구·산출물 |
|---|---|---|
| CRAWL-01, CRAWL-02 | T-DT-04 | 네트워크 기본 off, 식별 가능한 UA, robots·약관 확인, 호스트별 간격·상한, 차단 시 정지·사유 기록 |
| CRAWL-03, CRAWL-06 | T-DT-05 | 등급별 소스 큐·약관 관문, 조건부 GET·해시 변경 감지와 상태 복원. 03의 대기 브랜치는 완료 근거에서 제외한다 |
| CRAWL-04, CRAWL-05, CRAWL-08 | T-DT-04 | 목록·응답 검증, 기관별 어댑터 픽스처, 미탐색·차단 공백과 상태 요약. 미확보 사유는 분모에 남긴다 |
| CRAWL-07, CRAWL-09 | T-DT-01 | 상한 있는 스풀, 원본·관측 기록의 조건부 쓰기·해시 대조. 병합된 보관 계약과 도구를 T-DT-05 통합에서 사용한다 |
| CRAWL-10 | T-DT-03 | 원문 SHA-256과 쪽 번호를 가진 표 행·버전 파일을 표 복원 시험 입력으로 사용한다. 셀 좌표·불확실성의 수락은 docproc에서 검증한다 |
| CRAWL-11 | T-DT-05 | 제한된 메모리로 한 주기를 실행하고 중단 지점부터 재개하는 수집 실행기 |
| CRAWL-12 | T-DT-05 | ONJEON box에서 단일 실행, 정지, 하트비트 감시와 재부팅 뒤 복구를 담당하는 시작·정지·watchdog 스크립트 |
| CRAWL-13 | T-OP-05 | T-DT-05 실행기를 사용하는 수집 운영 절차를 소스 장애 런북에 작성한다. T-OP-07이 리허설에서 사용한다 |

T-DT-02의 텍스트 PDF 복원과 T-DT-06의 공개 가격 격자·조건별 비교에는 대응하는 독립 CRAWL 과제가 없다. 각각 docproc 수락 기준과 O02 소스별 조건·조회 한도를 따른다.

## 스케줄러·실행기와 운영에 남기는 요구

근거는 감독자 작업 디렉터리 `/workspace/onjeon-run`의 `program.json` 노드 `CRAWL-03-scheduler-queue`, `CRAWL-11-runner-memory-bounded`, `CRAWL-12-systemd-unit-template`, `CRAWL-13-runbook`의 `spec`·`acceptance`와 `crawler-design.md` §0이다. 아래 항목은 정본 과제에서 앞으로 제공할 산출물과 수락 시험이다.

- **CRAWL-03 → T-DT-05.** `scheduler_queue` 시험은 합성 CSV와 주입한 시계로 A 매일·B 매주·C 매월·D 일회성 백필의 기한을 검증한다. 소스별 일일 상한에 도달한 날의 추가 배정은 0건이고 다음 날 기한이 되면 다시 배정한다. `plan(now)`는 호스트 가용 시각과 기한 순서를 지킨다. 약관이 `allowed`인 소스만 실행 큐에 넣고, `unknown`·`restricted`·누락 소스는 모두 `skipped_terms`에 남긴다. 실패한 시도의 `last_attempt`와 `last_success`를 구분하고 상태 복원 뒤 계획을 재현한다. 이 시험의 구현·통과 증거는 T-DT-05의 인수 조건이다.
- **CRAWL-11 → T-DT-05.** 수동 단일 주기와 dry-run 반복 모드, 상태 JSON, 수집과 분리한 업로드·각 종료 코드를 제공한다. 기본은 dry-run이다. 실제 전송은 O17 범위 안의 수동 단일 주기에서 실행 플래그와 설정 및 환경 허용을 모두 요구한다. 픽스처 전 경로에서 약관 미확인 소스의 요청 0건, 403 뒤 재시도 0건과 gap 기록, 같은 내용의 두 번째 주기에 추가 스풀 0건을 확인한다. 단일 프로세스에서 호스트당 1개·전체 작업자 상한, 64 KiB 청크·객체당 64 MiB·목록 쪽 상한, 검증 후 스풀 정리를 시험한다. 48 MiB 합성 본문과 여러 작은 쪽의 시험은 최대 동시 힙 사용량 32 MiB 미만과 프로세스 최대 RSS 300 MB 이하를 모두 요구한다. Rust 실행기는 Python 전용 `tracemalloc`을 할당기 계측으로 대체해 본문 전체를 메모리에 모으면 실패하도록 한다. Python 전용 CLI·import 규칙은 기존 도구에만 적용하고, 실행기는 브라우저 없이 HTTP로 동작한다.
- **CRAWL-12 → T-DT-05.** 2026-10-21 소유자가 공유 Linux VM인 ONJEON box(PID 1 = tini)를 선택했다. Naver Cloud 신설·root 설치·systemd unit/timer 계획은 대체됐다. `services/collect/ops/`에 시작·정지·watchdog를 둔다. 운영 기준 경로는 `/workspace/onjeon-crawler/{state,spool,logs}`다. `flock`으로 중복 시작을 막고, `setsid/nohup`, nice 15·idle I/O, 사용 가능한 cgroup 또는 ulimit, 로그 회전·스풀 1.5 GB로 자원을 제한한다. 현행 O17에서 반복 시작·부팅·watchdog 재시작은 모두 [예약 실행 진입점](../../services/collect/ops/launch_scheduled.sh)을 사용한다. 이 명령은 실행기에 dry-run을 명시하고 네트워크 환경 허용을 끈다. `ENABLE_EXECUTE` 표식과 설정·환경 스위치를 모두 켜도 예약 실수집에는 별도의 O17 개정이 필요하다. 매 주기 heartbeat를 쓴다. STOP을 남기면 제한 시간 동안 잠금 해제를 기다린 뒤 필요할 때만 해당 프로세스 그룹을 종료한다. watchdog는 STOP이 있으면 재기동을 억제한다. 기존 부팅·주기 진입점에서 watchdog를 호출할 수 있게 한다. 임시 base-dir·모의 프로세스에서 강제 종료·재부팅 뒤 저널과 상태 DB의 멱등 재개, heartbeat가 3주기 넘게 늦을 때 재시작, 중복 시작·강제 종료 시 다른 프로세스 보호를 검증한다. 시작과 watchdog 재시작 양쪽에서 표식·네트워크 허용 조건을 함께 주고 모의 실행기에 전달된 인수, 수집 요청 0건, R2 쓰기 0건을 확인해야 인수한다.
- **CRAWL-13 → T-OP-05.** 소스 장애 런북(`docs/runbooks/crawler.md`)에 수집→스풀→검증·반영 흐름, dry-run·fixture·status·upload dry-run, 정지·재개, 박스 자원 제한을 담는다. 새 gap, 예산 80%, 업로드 실패, heartbeat 36시간 지연 알림마다 조치와 중지 조건을 적는다. 차단은 대기·공식 API 조사·문의·약관 재검토로 처리한다. 모의 → 소수 소스 수동 → 누락 공시실 발견 → 허용 소스 확대의 각 종료 기준과 실측·추정을 구분한다. T-OP-05는 내용 검사와 모의 절차 대조 기록을 인계한다.

실수집 전 런북에서 소스별 O02와 UA 연락처, 실데이터 열거용 국내 IP 환경 O19, O14의 소유자 보호 조치, O17의 지정 환경·동시 1·수동·고정 키 제한을 확인한다. 해시 접두어 기반 대량 반영에는 O17 개정이 먼저이고, 소유자가 승인한 한도에 따라 ADR-0017의 바이트·입장·원장 한도와 작업 파일을 검토해야 한다. CRAWL-13의 새 전용 토큰 발급·로컬 env 파일 배치안은 현행 D-04로 대체됐다. 기존 토큰은 ONJEON box secrets env에서만 읽는다. O17 자체의 잔여 조건과 O19 준비 여부는 각각 해당 관문에서 판정한다. 박스 선택은 설계 입력이며 현재 배포·실수집 상태는 별도 증거가 필요하다. [D-04](DEC-D-04.md) · [O02](DEC-O02.md) · [O14](DEC-O14.md) · [O17](DEC-O17.md) · [비용 제한](../../infra/r2/BUDGET.md)

## 감독자 계획 이관

감독자의 정본 선행 경로는 **T-OP-08 → T-OP-07 → T-DT-05 및 T-OP-05**다(화살표는 선행 과제를 가리킨다). 2026-12-01 운영 계획에는 T-OP-08에서 SKIPPED 상태인 CRAWL-13으로 가는 간선도 있었다. 감독자는 최종 과제에서 SKIPPED를 종료 상태로 취급하므로 이 간선으로는 런북 수락을 확인할 수 없다. 같은 날 T-DT-05·T-OP-05·T-OP-07도 선행 차단으로 SKIPPED였다. 각 정본 선행이 충족되면 감독자가 해당 작업을 재개해 실행기·런북·리허설 증거를 받는다.

기존 계획의 이관 후보는 다음과 같이 구성한다.

- T-DT-03·T-DT-04·T-DT-05·T-OP-05에 정본 입력·수락 조건·시험을 반영한다. T-DT-04는 T-DT-01과 감독자의 기존 선행 작업을 기다린다. 해결된 D-04 간선을 제거하고 O19는 `spec.decision_gates.real_data`에 둔다. T-DT-05의 예약 실수집 관문 O17은 `spec.decision_gates.release`에 둔다.
- T-OP-08의 `CRAWL-13-runbook` 간선을 제거한다. 미완료 CRAWL-03·11·12·13의 노드 정의 전체를 ID별 `retired_nodes`에 보존한다. 감독자의 `run_round()`가 순회하는 `nodes`에서 빠지므로 상태 파일이 NEW로 바뀌어도 발주할 수 없다. 병합된 9개 노드와 그 참조, 외부 `state/` 이력은 보존한다. 다른 실행 과제에 미이관 선행 간선이 있거나 같은 ID의 보존본이 다르면 도구가 해당 ID를 보고하고 후보 생성을 중단한다.

저장소 루트에서 기존 계획의 후보를 생성·검사한다. `--emit` 없이 운영 계획을 직접 검사하면 이관할 ID를 출력하고 1을 반환한다. 후보의 재검사 결과는 0이어야 한다. [감독자 계획 변환 도구](../../tools/project_collection_plan.py)

```sh
mkdir -p target
plan=/workspace/onjeon-run/program.json
python3 -I tools/project_collection_plan.py --emit "$plan" > target/collection-program.json
python3 -I tools/project_collection_plan.py target/collection-program.json
```

**빈 계획에서 시작할 때는 첫 감독자 기동 전에 다음 후보를 만든다.** 설치된 감독자의 `import_tasks()`는 `decision_index`의 각 값을 과제 목록으로 순회하므로 현행 원장의 `decided_by: null` 등에서 실패한다. `--fresh`는 이 체크아웃의 작업 계약을 읽고 임시 입력의 결정 색인에 네 단계의 과제 목록만 담는다. 설치된 가져오기 함수가 과제·결정 노드를 생성한 뒤 기존 계획과 같은 변환을 적용한다. 그 결과 O19 결정 노드는 존재하며 T-DT-04에서 O19는 실데이터 단계에만 걸린다.

```sh
mkdir -p target
python3 -I tools/project_collection_plan.py --fresh /workspace/onjeon-run/onjeonloop.py > target/fresh-collection-program.json
python3 -I tools/project_collection_plan.py target/fresh-collection-program.json
```

외부 `program.json` 설치는 감독자가 맡는다. 기존 계획은 발주와 계획 쓰기를 멈춘 상태에서 최신본으로 후보를 다시 생성·대조해 원자적으로 교체한다. 새 계획은 검증된 새 후보를 먼저 설치한 뒤 기동한다. 두 경로 모두 기존 파일을 읽는 `ensure_program()`으로 이어진다. 독립 CRAWL 시리즈를 주입하던 `add_crawler_nodes.py` 단계는 폐기한다.

## 이관 검증

2026-12-01 운영 계획 사본 1,644개에서 후보를 만들었다. 실행 목록 1,640개와 보존 목록 4개를 합치면 원래 ID가 모두 남고, 보존된 네 정의는 원본과 일치했다. 실행 목록에서 바뀐 정의는 네 정본 소유 과제와 T-OP-08이었다. 감독자 소스(SHA-256 `faa67cf853a375b091ed4471363dcd8fbc653269e73a1815ef170c870ac4a3e1`)로 생성한 새 후보는 91개(빌드 68·결정 23)였고, 두 후보 모두 재검사에서 0을 반환했다.

아래 회귀 시험은 설치된 감독자 소스의 사본과 임시 설정·상태를 사용한다. CRAWL-02가 MERGED일 때 NEW로 되돌린 CRAWL-03이 기존 그래프에서는 실행 가능하고 이관 후에는 네 과제 모두 발주 목록에서 빠지는지 확인한다. 새 계획에서는 O19가 NEW여도 T-DT-01·T-OP-09가 MERGED이면 T-DT-04를 실행할 수 있는지 확인한다. [이관 회귀 시험](../../tools/tests/test_collection_plan_handoff.py)

```sh
ONJEON_SUPERVISOR=/workspace/onjeon-run/onjeonloop.py python3 -I -m unittest discover -s tools/tests -p test_collection_plan_handoff.py -v
```

설치된 감독자를 포함한 인계 회귀 12건이 통과했다. 전체 Python 도구 시험은 표준 임시 디렉터리에서 1,866건 중 생략 6건·실패 0건이었고, 실행기 검증 84건과 Rust 작업 공간·순서·시나리오 API·온톨로지 시험도 통과했다. 설계 명세 검사는 기계 검사 47/47·존재 검사 72/72였다.

T-DT-03의 CRAWL-10 인계 시험은 합성 원문에서 버전 CSV를 생성하고 다시 읽는다. 담보별 원문 SHA-256, 쪽 3·4·5, 금액, 검토 상태와 추출기 버전·파일 해시를 대조했다. 잘못된 원문 해시·쪽·추출기 버전을 각각 주입하면 같은 시험이 실패했다. 후속 `services/docproc/tests/test_table_restoration.py`는 T-DT-03 구현 시 제출할 수락 시험이다. 이 행을 입력으로 셀 좌표와 불확실성 보류를 검증해야 한다. [합성 원문](../../tools/tests/fixtures/crawler/sample_table.txt) · [버전 CSV 시험](../../tools/tests/test_crawler_tables.py) · [T-DT-03 작업 계약](../blueprint/proposals/설계검토_결과/tasks.json)

[예약 실행 음성 시험](../../services/collect/ops/test_scheduled_launcher.sh)은 임시 경로에 `state/ENABLE_EXECUTE`를 만들고 `network_enabled=true`와 `ONJEON_CRAWLER_ALLOW_NETWORK=1`을 설정한 뒤 실제 예약 실행 진입점을 호출한다. 모의 수집기가 받은 명령은 `run --loop --dry-run`과 픽스처 경로였고 네트워크 허용 값은 0이었다. 같은 시험에서 진입점 사본을 표식만으로 `--execute`를 넘기는 이전 규칙으로 바꾸자 종료 코드 1로 실패했다. 현재 병합된 원본 보관 CLI에는 아직 `run` 하위 명령이 없다. T-DT-05에서 수집 실행기와 시작·watchdog 스크립트를 연결한 뒤 두 시작 경로 모두에서 이 음성 조건과 복구를 검증한다. 실데이터 열거 증거는 O19 뒤 T-DT-04에서 제출한다.

T-OP-08은 09 대응표의 실제 증거와 원장으로 판정한다. P01~P03은 open이다. P02의 확보 분자에는 원본 보존·구획 추출·승인된 판 연결이 모두 필요하다. 범위나 제품 완료 증거 자체를 바꾸려면 ADR-0019의 변경 절차를 따른다. [09 제품 목적 대응표](../blueprint/proposals/설계검토_결과/09_제품목적_대응표.md) · [출시 판정기](../../tools/release_readiness/README.md)
