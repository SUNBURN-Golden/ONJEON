# L0~L1 수집 계획 결정 — T-DT 작업 계약과 CRAWL-01~14의 이관

2026-12-01 ONJEON autoloop 채택 · 가역적 설계 결정

**수집·보존과 후속 문서 복원의 정본은 T-DT-01~06이다.** CRAWL-01~14의 독립 발주는 종료한다. 병합된 Python 도구와 픽스처 시험은 아래 과제에서 재사용한다. 소스 장애 운영 런북은 기존 운영 과제 T-OP-05가 맡는다. BLUEPRINT §0.1과 ADR-0019에 따라 작업 소유권·개별 수락 기준은 `tasks.json`, 제품 완료 증거는 09 대응표를 따른다. [BLUEPRINT](../BLUEPRINT.md) · [ADR-0019](ADR-0019-제품-완료와-작업-계약-한정-채택.md) · [작업 계약](../blueprint/proposals/설계검토_결과/tasks.json)

## 병합 현황과 과제별 대응

기준 이력 `3021a4f`에서 T-DT-01의 Rust 원본 보관 클라이언트(`services/collect`, `c915729`)와 T-DT-02의 PDF 구획·조항 복원기(`services/docproc`, `b0b6942`)는 이미 병합됐다. 상태 원장에는 병합 SHA가 있고 수락 상태·과제 증거 경로는 비어 있다. 운영 계획에서 CRAWL-01·02·04~10의 9건은 MERGED, 03은 PARKED, 11~13은 SKIPPED, 14는 NEW였다. [병합 원장](../blueprint/progress/tasks_state.json) · [Python 도구](../../tools/crawler/) · [CRAWL-09 업로더의 검증 범위](../../tools/crawler/UPLOADER.md)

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
| CRAWL-14 | T-DT-03, T-DT-04 | 공개 공시의 보조 표 후보 추출(T-DT-03)과 신규 사이트 형식 진단(T-DT-04) |

T-DT-02의 텍스트 PDF 복원과 T-DT-06의 공개 가격 격자·조건별 비교에는 대응하는 독립 CRAWL 과제가 없다. 각각 docproc 수락 기준과 O02 소스별 조건·조회 한도를 따른다.

운영 `program.json`의 `CRAWL-14-deepseek-flash-extractor` 제목·명세에는 **2026-11-05 준태님의 DeepSeek Flash 승인**이 있다. 대상은 공개 보험사 공시였고 별도의 크롤러 월 상한 없이 소유자가 충전하며 호출별 사용량을 기록하는 조건이었다. T-DT-03은 격리된 문서 복원 경계와 AI 게이트웨이 인계를 담당한다. 모의 제공자 시험에서 CRAWL-10 행 검증, 원문 해시·쪽 대조, `needs_review`, 제한된 백오프와 큐 보존, 호출별 계량을 확인한다. T-DT-04는 `format_label`·`confidence`를 진단 후보로 다루고 현재 수집·변경 감지·스풀·업로드 경로가 규칙 기반인지 시험한다. 두 과제의 수락 시험은 픽스처와 모의 제공자를 쓴다. 실제 제공자 경로는 AI 게이트웨이의 실행·비용 정책과 문서별 전송 범위를 적용받는다. [AI 게이트웨이](../../services/ai-gateway/README.md)

## 스케줄러·실행기와 운영에 남기는 요구

근거는 감독자 작업 디렉터리 `/workspace/onjeon-run`의 `program.json` 노드 `CRAWL-03-scheduler-queue`, `CRAWL-11-runner-memory-bounded`, `CRAWL-12-systemd-unit-template`, `CRAWL-13-runbook`의 `spec`·`acceptance`와 `crawler-design.md` §0이다. 아래 항목은 정본 과제에서 앞으로 제공할 산출물과 수락 시험이다.

- **CRAWL-03 → T-DT-05.** `scheduler_queue` 시험은 합성 CSV와 주입한 시계로 A 매일·B 매주·C 매월·D 일회성 백필의 기한을 검증한다. 소스별 일일 상한에 도달한 날의 추가 배정은 0건이고 다음 날 기한이 되면 다시 배정한다. `plan(now)`는 호스트 가용 시각과 기한 순서를 지킨다. 약관이 `allowed`인 소스만 실행 큐에 넣고, `unknown`·`restricted`·누락 소스는 모두 `skipped_terms`에 남긴다. 실패한 시도의 `last_attempt`와 `last_success`를 구분하고 상태 복원 뒤 계획을 재현한다. 이 시험의 구현·통과 증거는 T-DT-05의 인수 조건이다.
- **CRAWL-11 → T-DT-05.** 수동 단일 주기와 dry-run 반복 모드, 상태 JSON, 수집과 분리한 업로드·각 종료 코드를 제공한다. 기본은 dry-run이다. 실제 전송은 O17 범위 안의 수동 단일 주기에서 실행 플래그와 설정 및 환경 허용을 모두 요구한다. 픽스처 전 경로에서 약관 미확인 소스의 요청 0건, 403 뒤 재시도 0건과 gap 기록, 같은 내용의 두 번째 주기에 추가 스풀 0건을 확인한다. 단일 프로세스에서 호스트당 1개·전체 작업자 상한, 64 KiB 청크·객체당 64 MiB·목록 쪽 상한, 검증 후 스풀 정리를 시험한다. 48 MiB 합성 본문과 여러 작은 쪽의 시험은 최대 동시 힙 사용량 32 MiB 미만과 프로세스 최대 RSS 300 MB 이하를 모두 요구한다. Rust 실행기는 Python 전용 `tracemalloc`을 할당기 계측으로 대체해 본문 전체를 메모리에 모으면 실패하도록 한다. Python 전용 CLI·import 규칙은 기존 도구에만 적용하고, 실행기는 브라우저 없이 HTTP로 동작한다.
- **CRAWL-12 → T-DT-05.** 2026-10-21 소유자가 공유 Linux VM인 ONJEON box(PID 1 = tini)를 선택했다. Naver Cloud 신설·root 설치·systemd unit/timer 계획은 대체됐다. `services/collect/ops/`에 시작·정지·watchdog를 둔다. 운영 기준 경로는 `/workspace/onjeon-crawler/{state,spool,logs}`다. `flock`으로 중복 시작을 막고, `setsid/nohup`, nice 15·idle I/O, 사용 가능한 cgroup 또는 ulimit, 로그 회전·스풀 1.5 GB로 자원을 제한한다. 현행 O17에서 반복 시작·부팅·watchdog 재시작은 모두 [예약 실행 진입점](../../services/collect/ops/launch_scheduled.sh)을 사용한다. 이 명령은 실행기에 dry-run을 명시하고 네트워크 환경 허용을 끈다. `ENABLE_EXECUTE` 표식과 설정·환경 스위치를 모두 켜도 예약 실수집에는 별도의 O17 개정이 필요하다. 매 주기 heartbeat를 쓴다. STOP을 남기면 제한 시간 동안 잠금 해제를 기다린 뒤 필요할 때만 해당 프로세스 그룹을 종료한다. watchdog는 STOP이 있으면 재기동을 억제한다. 기존 부팅·주기 진입점에서 watchdog를 호출할 수 있게 한다. 임시 base-dir·모의 프로세스에서 강제 종료·재부팅 뒤 저널과 상태 DB의 멱등 재개, heartbeat가 3주기 넘게 늦을 때 재시작, 중복 시작·강제 종료 시 다른 프로세스 보호를 검증한다. 시작과 watchdog 재시작 양쪽에서 표식·네트워크 허용 조건을 함께 주고 모의 실행기에 전달된 인수, 수집 요청 0건, R2 쓰기 0건을 확인해야 인수한다.
- **CRAWL-13 → T-OP-05.** 소스 장애 런북(`docs/runbooks/crawler.md`)에 수집→스풀→검증·반영 흐름, dry-run·fixture·status·upload dry-run, 정지·재개, 박스 자원 제한을 담는다. 새 gap, 예산 80%, 업로드 실패, heartbeat 36시간 지연 알림마다 조치와 중지 조건을 적는다. 차단은 대기·공식 API 조사·문의·약관 재검토로 처리한다. 모의 → 소수 소스 수동 → 누락 공시실 발견 → 허용 소스 확대의 각 종료 기준과 실측·추정을 구분한다. T-OP-05는 내용 검사와 모의 절차 대조 기록을 인계한다.

실수집 전 런북에서 소스별 O02와 UA 연락처, 실데이터 열거용 국내 IP 환경 O19, O14의 소유자 보호 조치, O17의 지정 환경·동시 1·수동·고정 키 제한을 확인한다. 해시 접두어 기반 대량 반영에는 O17 개정이 먼저이고, 소유자가 승인한 한도에 따라 ADR-0017의 바이트·입장·원장 한도와 작업 파일을 검토해야 한다. CRAWL-13의 새 전용 토큰 발급·로컬 env 파일 배치안은 현행 D-04로 대체됐다. 기존 토큰은 ONJEON box secrets env에서만 읽는다. O17 자체의 잔여 조건과 O19 준비 여부는 각각 해당 관문에서 판정한다. 박스 선택은 설계 입력이며 현재 배포·실수집 상태는 별도 증거가 필요하다. [D-04](DEC-D-04.md) · [O02](DEC-O02.md) · [O14](DEC-O14.md) · [O17](DEC-O17.md) · [비용 제한](../../infra/r2/BUDGET.md)

## 감독자 계획 이관

감독자의 정본 선행 경로는 **T-OP-08 → T-OP-07 → T-DT-05 및 T-OP-05**다(화살표는 선행 과제를 가리킨다). T-OP-05는 런북이 사용하는 T-DT-05 실행기를 기다린다. 종전 CRAWL-13 간선의 SKIPPED는 감독자에서 최종 과제의 종료 상태로 취급됐으며 런북 수락 근거에는 포함되지 않는다. 2026-12-01 운영 상태에서 T-DT-04는 수정 횟수를 소진해 PARKED였고 T-DT-03·05·06과 T-OP-05·07은 선행 차단으로 SKIPPED였다. 두 상태 모두 감독자 자동 발주를 멈추므로 계획 교체 후 상태 재등록 단계가 필요하다.

기존 계획의 이관 후보는 다음과 같이 구성한다.

- T-DT-03·T-DT-04·T-DT-05·T-OP-05에 정본 입력·수락 조건·시험을 반영한다. T-DT-04는 T-DT-01과 감독자의 기존 선행 작업을 기다린다. 해결된 D-04 간선을 제거하고 O19는 `spec.decision_gates.real_data`에 둔다. T-DT-05의 예약 실수집 관문 O17은 `spec.decision_gates.release`에 둔다.
- T-OP-08의 `CRAWL-13-runbook` 간선을 제거한다. 미완료 CRAWL-03·11·12·13·14의 노드 정의 전체를 ID별 `retired_nodes`에 보존한다. 감독자의 `run_round()`가 순회하는 `nodes`에서 빠지므로 상태 파일이 NEW여도 발주할 수 없다. 병합된 9개 노드와 그 참조, 외부 `state/` 이력은 보존한다. 다른 실행 과제에 미이관 선행 간선이 있거나 같은 ID의 보존본이 다르면 도구가 해당 ID를 보고하고 후보 생성을 중단한다.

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

외부 계획·상태 설치는 감독자가 맡는다. 기존 계획의 이관 순서는 다음과 같다.

1. 감독자와 다른 계획 쓰기 작업을 멈춘다. 최신 `program.json`으로 위 후보를 다시 생성·검사한다. 원본을 백업한 다음 같은 파일시스템에서 후보를 `program.json`으로 원자적으로 교체한다.
2. T-DT-04에 기존 PR이 기록돼 있으면 그 PR·브랜치를 재개할 수 있는지 확인한다(2026-12-01 기록은 PR #144). 그 상태를 포함해 다음 명령을 실행한다. 도구는 감독자의 `state/daemon.lock`을 획득하고 설치된 계획을 다시 검사한 뒤 상태 파일을 건별로 원자적으로 교체한다.

   ```sh
   python3 -I tools/project_collection_plan.py --resume /workspace/onjeon-run
   ```

3. `requeued as`로 보고된 과제를 감독자의 정상 발주로 재개한다. T-DT-04의 PARKED와 해당 과제들의 선행 차단 SKIPPED를 대상으로 하며 직접 선행이 모두 MERGED일 때만 재등록한다. 기존 PR이 있으면 `REVIEW`와 `force_fix`로 이관 계약을 적용하고 기존 이슈·PR·head·base를 사용한다. PR이 없는 과제는 `NEW`로 복귀한다. 소진 횟수·리스·재시도·캐시를 초기화하고 원래 상태 전체를 `pre_collection_handoff`에 보존하며 `hist` 끝에 재등록을 기록한다. 재실행은 이미 이관한 상태와 MERGED·결정 대기·타 과제 기록을 그대로 둔다.
4. `waiting for`로 보고된 선행 과제를 기존 감독자 절차로 해결한다. 선행이 병합되는 차례마다 감독자를 멈추고 같은 명령을 다시 실행한다. 이관 시점에는 T-DT-04부터 재개할 수 있으며 T-DT-05·T-OP-05·T-OP-07은 각 선행이 충족될 때 순서대로 재등록한다.

새 상태 디렉터리에서 시작할 때는 검증된 새 후보를 설치한 뒤 기동한다. 새 상태의 정본 과제는 처음부터 NEW이며 동일한 CRAWL-14 수락 조건을 갖는다. 두 경로 모두 설치된 파일을 읽는 `ensure_program()`으로 이어진다. 독립 CRAWL 시리즈를 주입하던 `add_crawler_nodes.py` 단계는 폐기한다.

## 이관 검증

2026-12-01 운영 계획 사본 1,644개에서 실행 목록 1,639개와 보존 목록 5개를 생성했다. 모든 원본 ID가 남았고 보존된 다섯 정의는 원본과 일치했다. 실행 목록에서 바뀐 정의는 네 정본 소유 과제와 T-OP-08이었다. 감독자 소스(SHA-256 `faa67cf853a375b091ed4471363dcd8fbc653269e73a1815ef170c870ac4a3e1`)로 생성한 새 후보는 91개(빌드 68·결정 23)였고, 두 후보 모두 재검사에서 0을 반환했다.

아래 회귀 시험은 설치된 감독자 소스의 사본과 임시 설정·상태를 사용한다. CRAWL-03과 CRAWL-14는 직접 선행이 MERGED인 기존 그래프에서 실행 가능했다. 이관 후 미완료 다섯 과제 모두 발주 목록에서 빠졌으며 두 계획의 T-DT-03·04에는 CRAWL-14 수락 조건이 들어갔다. 새 계획의 T-DT-04는 O19가 NEW여도 T-DT-01·T-OP-09가 MERGED이면 발주할 수 있었다. 운영 상태 사본에서 T-DT-04의 기존 PR을 REVIEW로 되돌렸고 T-DT-03·05·06과 T-OP-05·07은 각 선행을 합성으로 MERGED 처리한 뒤 NEW에서 발주 가능한 상태가 됐다. 회귀 시험은 재등록 전 발주 불가, 재등록 후 `runnable()` 통과, 기존 PR의 `force_fix` 진입, 원본 이력 보존, 재실행 시 변경 0건, 감독자 잠금 중 변경 0건을 확인한다. [이관 회귀 시험](../../tools/tests/test_collection_plan_handoff.py)

```sh
ONJEON_SUPERVISOR=/workspace/onjeon-run/onjeonloop.py python3 -I -m unittest discover -s tools/tests -p test_collection_plan_handoff.py -v
```

설치된 감독자를 포함한 인계 회귀 14건이 통과했다. 전체 Python 도구 시험은 1,868건 중 생략 6건·실패 0건이었고, 실행기 검증 84건과 Rust 작업 공간·순서·시나리오 API·온톨로지 시험도 통과했다. 설계 명세 검사는 기계 검사 47/47·존재 검사 72/72였다. Compose·docproc의 로컬 시험은 통과했고 두 실기동 시험은 Docker Compose 부재로 실행할 수 없었다. CRAWL-14의 작업별 수락 시험은 해당 과제의 후속 산출물이다.

T-DT-03의 CRAWL-10 인계 시험은 합성 원문에서 버전 CSV를 생성하고 다시 읽는다. 담보별 원문 SHA-256, 쪽 3·4·5, 금액, 검토 상태와 추출기 버전·파일 해시를 대조했다. 잘못된 원문 해시·쪽·추출기 버전을 각각 주입하면 같은 시험이 실패했다. 후속 `services/docproc/tests/test_table_restoration.py`는 T-DT-03 구현 시 제출할 수락 시험이다. 이 행을 입력으로 셀 좌표와 불확실성 보류를 검증해야 한다. [합성 원문](../../tools/tests/fixtures/crawler/sample_table.txt) · [버전 CSV 시험](../../tools/tests/test_crawler_tables.py) · [T-DT-03 작업 계약](../blueprint/proposals/설계검토_결과/tasks.json)

[예약 실행 음성 시험](../../services/collect/ops/test_scheduled_launcher.sh)은 임시 경로에 `state/ENABLE_EXECUTE`를 만들고 `network_enabled=true`와 `ONJEON_CRAWLER_ALLOW_NETWORK=1`을 설정한 뒤 실제 예약 실행 진입점을 호출한다. 모의 수집기가 받은 명령은 `run --loop --dry-run`과 픽스처 경로였고 네트워크 허용 값은 0이었다. 같은 시험에서 진입점 사본을 표식만으로 `--execute`를 넘기는 이전 규칙으로 바꾸자 종료 코드 1로 실패했다. 현재 병합된 원본 보관 CLI에는 아직 `run` 하위 명령이 없다. T-DT-05에서 수집 실행기와 시작·watchdog 스크립트를 연결한 뒤 두 시작 경로 모두에서 이 음성 조건과 복구를 검증한다. 실데이터 열거 증거는 O19 뒤 T-DT-04에서 제출한다.

T-OP-08은 09 대응표의 실제 증거와 원장으로 판정한다. P01~P03은 open이다. P02의 확보 분자에는 원본 보존·구획 추출·승인된 판 연결이 모두 필요하다. 범위나 제품 완료 증거 자체를 바꾸려면 ADR-0019의 변경 절차를 따른다. [09 제품 목적 대응표](../blueprint/proposals/설계검토_결과/09_제품목적_대응표.md) · [출시 판정기](../../tools/release_readiness/README.md)
