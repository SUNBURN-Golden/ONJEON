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
| CRAWL-14 | T-DT-03, T-DT-04, T-DT-05 | 공개 공시의 보조 표 후보 추출(T-DT-03), 신규 사이트 형식 진단(T-DT-04), 통합 수집 경로의 모델 호출 0건 시험(T-DT-05). 실 제공자 어댑터는 폐기한다 |

T-DT-02의 텍스트 PDF 복원과 T-DT-06의 공개 가격 격자·조건별 비교에는 대응하는 독립 CRAWL 과제가 없다. 각각 docproc 수락 기준과 O02 소스별 조건·조회 한도를 따른다.

운영 `program.json`의 `CRAWL-14-deepseek-flash-extractor` 제목·명세에는 **2026-11-05 준태님의 DeepSeek Flash 승인**이 있다. 대상은 공개 보험사 공시였고 별도의 크롤러 월 상한 없이 소유자가 충전하며 호출별 사용량을 기록하는 조건이었다. **실 DeepSeek Flash 제공자 어댑터는 수집 계획에서 폐기한다.** CRAWL-14의 승인 기록은 이력으로 보존한다. 후속 제공자 도입은 AI 게이트웨이에서 별도 작업으로 결정할 수 있다. [AI 게이트웨이](../../services/ai-gateway/README.md)

T-DT-03은 격리된 문서 복원 경계와 AI 게이트웨이 인계를 담당한다. 모의 제공자 시험에서 CRAWL-10 행 검증, 원문 해시·쪽 대조, `needs_review`, 제한된 백오프와 큐 보존, 호출별 계량을 확인한다. T-DT-04의 `adapters` 시험은 모의 분류기의 `format_label`·`confidence`, 형식 미확인 시 gap, 정규 어댑터 열거의 모델 호출 0건을 확인한다. T-DT-05의 `box_runner` 시험은 합성 소스와 모의 보관소에서 정상 열거·변경 감지·스풀·검증 업로드를 끝까지 실행하고 모델 호출이 0건인지 확인한다.

## 스케줄러·실행기와 운영에 남기는 요구

근거는 감독자 작업 디렉터리 `/workspace/onjeon-run`의 `program.json` 노드 `CRAWL-03-scheduler-queue`, `CRAWL-11-runner-memory-bounded`, `CRAWL-12-systemd-unit-template`, `CRAWL-13-runbook`의 `spec`·`acceptance`와 `crawler-design.md` §0이다. 아래 항목은 정본 과제에서 앞으로 제공할 산출물과 수락 시험이다.

- **CRAWL-03 → T-DT-05.** `scheduler_queue` 시험은 합성 CSV와 주입한 시계로 A 매일·B 매주·C 매월·D 일회성 백필의 기한을 검증한다. 소스별 일일 상한에 도달한 날의 추가 배정은 0건이고 다음 날 기한이 되면 다시 배정한다. `plan(now)`는 호스트 가용 시각과 기한 순서를 지킨다. 약관이 `allowed`인 소스만 실행 큐에 넣고, `unknown`·`restricted`·누락 소스는 모두 `skipped_terms`에 남긴다. 실패한 시도의 `last_attempt`와 `last_success`를 구분하고 상태 복원 뒤 계획을 재현한다. 이 시험의 구현·통과 증거는 T-DT-05의 인수 조건이다.
- **CRAWL-11 → T-DT-05.** 수동 단일 주기와 dry-run 반복 모드, 상태 JSON, 수집과 분리한 업로드·각 종료 코드를 제공한다. 기본은 dry-run이다. 실제 전송은 O17 범위 안의 수동 단일 주기에서 실행 플래그와 설정 및 환경 허용을 모두 요구한다. 픽스처 전 경로에서 약관 미확인 소스의 요청 0건, 403 뒤 재시도 0건과 gap 기록, 같은 내용의 두 번째 주기에 추가 스풀 0건을 확인한다. 단일 프로세스에서 호스트당 1개·전체 작업자 상한, 64 KiB 청크·객체당 64 MiB·목록 쪽 상한, 검증 후 스풀 정리를 시험한다. 48 MiB 합성 본문과 여러 작은 쪽의 시험은 최대 동시 힙 사용량 32 MiB 미만과 프로세스 최대 RSS 300 MB 이하를 모두 요구한다. Rust 실행기는 Python 전용 `tracemalloc`을 할당기 계측으로 대체해 본문 전체를 메모리에 모으면 실패하도록 한다. Python 전용 CLI·import 규칙은 기존 도구에만 적용하고, 실행기는 브라우저 없이 HTTP로 동작한다.
- **CRAWL-12 → T-DT-05.** 2026-10-21 소유자가 공유 Linux VM인 ONJEON box(PID 1 = tini)를 선택했다. Naver Cloud 신설·root 설치·systemd unit/timer 계획은 대체됐다. `services/collect/ops/`에 시작·정지·watchdog를 둔다. 운영 기준 경로는 `/workspace/onjeon-crawler/{state,spool,logs}`다. `flock`으로 중복 시작을 막고, `setsid/nohup`, nice 15·idle I/O, 사용 가능한 cgroup 또는 ulimit, 로그 회전·스풀 1.5 GB로 자원을 제한한다. 현행 O17에서 반복 시작·부팅·watchdog 재시작은 모두 [예약 실행 진입점](../../services/collect/ops/launch_scheduled.sh)을 사용한다. 이 명령은 실행기에 dry-run을 명시하고 네트워크 환경 허용을 끈다. `ENABLE_EXECUTE` 표식과 설정·환경 스위치를 모두 켜도 예약 실수집에는 별도의 O17 개정이 필요하다. 매 주기 heartbeat를 쓴다. STOP을 남기면 제한 시간 동안 잠금 해제를 기다린 뒤 필요할 때만 해당 프로세스 그룹을 종료한다. watchdog는 STOP이 있으면 재기동을 억제한다. 기존 부팅·주기 진입점에서 watchdog를 호출할 수 있게 한다. 임시 base-dir·모의 프로세스에서 강제 종료·재부팅 뒤 저널과 상태 DB의 멱등 재개, heartbeat가 3주기 넘게 늦을 때 재시작, 중복 시작·강제 종료 시 다른 프로세스 보호를 검증한다. 시작과 watchdog 재시작 양쪽에서 표식·네트워크 허용 조건을 함께 주고 모의 실행기에 전달된 인수, 수집 요청 0건, R2 쓰기 0건을 확인해야 인수한다.
- **CRAWL-13 → T-OP-05.** 소스 장애 런북(`docs/runbooks/crawler.md`)에 수집→스풀→검증·반영 흐름, dry-run·fixture·status·upload dry-run, 정지·재개, 박스 자원 제한을 담는다. 새 gap, 예산 80%, 업로드 실패, heartbeat 36시간 지연 알림마다 조치와 중지 조건을 적는다. 차단은 대기·공식 API 조사·문의·약관 재검토로 처리한다. 모의 → 소수 소스 수동 → 누락 공시실 발견 → 허용 소스 확대의 각 종료 기준과 실측·추정을 구분한다. T-OP-05는 내용 검사와 모의 절차 대조 기록을 인계한다. 서킷 브레이커·롤백 연습 스크립트(`tools/drills/circuit_breaker.sh`, `tools/drills/rollback.sh`)가 기존 허용 경로 밖에 있어 T-OP-05의 `allowed_paths`·`produces`·`conflict_paths`에 `tools/drills/**`를 부여해 세 필수 시험 모두 허용 경로 안에서 작성·실행할 수 있게 한다.

실수집 전 런북에서 소스별 O02와 UA 연락처, 실데이터 열거용 국내 IP 환경 O19, O14의 소유자 보호 조치, O17의 지정 환경·동시 1·수동·고정 키 제한을 확인한다. 해시 접두어 기반 대량 반영에는 O17 개정이 먼저이고, 소유자가 승인한 한도에 따라 ADR-0017의 바이트·입장·원장 한도와 작업 파일을 검토해야 한다. CRAWL-13의 새 전용 토큰 발급·로컬 env 파일 배치안은 현행 D-04로 대체됐다. 기존 토큰은 ONJEON box secrets env에서만 읽는다. O17 자체의 잔여 조건과 O19 준비 여부는 각각 해당 관문에서 판정한다. 박스 선택은 설계 입력이며 현재 배포·실수집 상태는 별도 증거가 필요하다. [D-04](DEC-D-04.md) · [O02](DEC-O02.md) · [O14](DEC-O14.md) · [O17](DEC-O17.md) · [비용 제한](../../infra/r2/BUDGET.md)

## 감독자 계획 이관

감독자의 정본 선행 경로는 **T-OP-08 → T-OP-07 → T-DT-05 및 T-OP-05**이며, `tasks.json`의 `T-OP-08`은 `T-OP-07`·`T-KN-14`·`T-CT-07`과 잔여 어휘 과제 **`T-CT-09`**를 모두 요구한다(화살표는 선행 과제를 가리킨다). T-OP-05는 런북이 사용하는 T-DT-05 실행기를 기다린다. 설치된 감독자(`onjeonloop.py`)는 유일한 `final: true` 노드에 두 가지 동작을 함께 묶는다: `run_pending_audit()`가 새로 생성한 감리 노드를 `final: true` 노드의 `deps`에 자동 추가하고, `node_step()`은 `final: true` 노드에서 `PARKED`·`SKIPPED`·`DECISION_REQUIRED` 선행을 통과시킨다. 반대로 `T-OP-08`의 `final`을 `false`로 내리면 새 감리 노드가 `T-OP-08` 선행에 자동 연결되지 않아 우회될 수 있고, 기존 운영 계획의 `PARKED` 감리(2026-12-02 기준 39건, 예: `audit8-compose-image-digests`)와 `DECISION_REQUIRED` 감리(12건, 예: `audit6-d04-token-vs-gate`)가 각각 `T-OP-08`을 `SKIPPED`로 보내거나 영구 대기시키는 추가 차단으로 바뀐다. 반면 `final: true`만 두고 상태 보류 없이 기동하면 리허설 `T-OP-07`이 `SKIPPED`여도 `T-OP-08`이 먼저 발주될 수 있다. 2026-12-01 운영 상태에서 T-DT-04는 수정 횟수를 소진해 PARKED였고(2026-12-02 운영자가 `agy_requeue`를 대기 등록), T-DT-03·05·06과 T-OP-05·07은 선행 차단으로 SKIPPED였다. 따라서 계획 교체 시 `T-OP-08`의 누락 정본 선행(`T-CT-09` 및 `DEC-CANON-T-CT-09`)을 반영하고 **`T-OP-08`을 유일한 `final: true` 노드로 유지**하며, 감독자 재기동 전 `--resume`으로 정본 선행이 모두 `MERGED`될 때까지 `T-OP-08`에 관리형 `SKIPPED` 보류(`collection_handoff_hold: true`)를 걸어 단계별로 복구한다.

기존 계획의 이관 후보는 다음과 같이 구성한다.

- T-DT-01~06·T-OP-05·T-OP-07·T-OP-08의 정본 선행을 확인하고 누락 간선을 복원한다. 선행 노드 자체가 없거나 T-OP-08 → T-OP-07 → 두 수집 소유 과제의 경로가 끊겼으면 후보 생성과 재검사를 중단한다(exit 2). `T-OP-08`의 정본 선행 중 `canon_change`가 필요한 과제(`T-CT-09`)는 자신의 선행(`T-CT-01~03`)과 정본 변경 승인 노드(`DEC-CANON-T-CT-09`)까지 검증한다. 운영 계획에 `T-CT-09`·`DEC-CANON-T-CT-09`가 빠져 있으면 `--supervisor /workspace/onjeon-run/onjeonloop.py`로 설치된 감독자의 가져오기 함수에서 누락 선행 노드를 가져와 삽입하고 `T-OP-08` 간선을 연결한다. T-DT-03·04·05·T-OP-05의 정본 입력·수락 조건·시험·허용 경로(T-OP-05의 `tools/drills/**` 포함)를 반영하고 기존 계획에 남은 T-DT-04의 통합 시험 조건을 현재 어댑터 조건으로 교체한다. T-DT-04는 해결된 D-04 간선을 제거하고 O19는 `spec.decision_gates.real_data`에 둔다. T-DT-05의 예약 실수집 관문 O17은 `spec.decision_gates.release`에 둔다. `T-OP-08` 외의 어떤 노드에도 `final: true`를 허용하지 않는다(수집·정본 변경 노드는 `false`로 정리하고 그 밖의 노드가 `final: true`이면 exit 2로 중단한다).
- T-OP-08의 `CRAWL-13-runbook` 간선을 제거하고 `tasks.json`의 정본 선행(`T-OP-07`·`T-KN-14`·`T-CT-07`·`T-CT-09`)과 비은퇴 감리 노드(`audit<N>-*`)를 모두 `T-OP-08.deps`에 유지·복원하며 감독자 계획의 `final` 플래그를 `true`로 고정한다(`tasks.json`의 `final_gate: true`와 일치한다). 이로써 `onjeonloop.py`의 `run_pending_audit()`가 새 감리 노드를 항상 `T-OP-08.deps`에 자동 연결하고(`NEW`·`BUILT`·`REVIEW` 상태인 동안 `T-OP-08`은 발주되지 않는다), 이관 도구의 재검사 역시 미연결 감리 노드나 `final: true` 이탈을 거부한다(exit 1). 동시에 기존 `final: true` 동작대로 `PARKED`·`DECISION_REQUIRED` 감리 선행은 `T-OP-08`을 `SKIPPED`로 보내거나 영구 차단하지 않는다. 미완료 CRAWL-03·11·12·13·14의 노드 정의 전체를 ID별 `retired_nodes`에 보존한다. 감독자의 `run_round()`가 순회하는 `nodes`에서 빠지므로 상태 파일이 NEW여도 발주할 수 없다. 병합된 9개 노드와 그 참조, 외부 `state/` 이력은 보존한다. 다른 실행 과제에 미이관 선행 간선이 있거나 같은 ID의 보존본이 다르면 도구가 해당 ID를 보고하고 후보 생성을 중단한다.
- 2026-12-02 운영 상태에는 `T-OP-08`의 비정본 감리 선행 중 종료 상태 `NO_DIFF`인 항목이 두 건(`audit1-sources-yml-vars-via-env`, `audit8-gitignore-secret-patterns`) 있다. `onjeonloop.py`는 `NO_DIFF` 노드를 재실행하지 않으며(`AUTOLOOP_RESULT.md`의 확인 필요 목록에도 올리지 않는다), `final: true`에서도 `NO_DIFF`를 허용 집합(`MERGED`·`PARKED`·`SKIPPED`·`DECISION_REQUIRED`)에서 제외해 `T-OP-08`의 발주를 막는다. 이 중 `audit8-gitignore-secret-patterns`는 루트 `.gitignore` 허용 경로 부재로 빌더가 `STATUS: DECISION_REQUIRED`로 멈춘 미해결 보안 감리이므로 자동으로 제외하거나 `MERGED`로 꾸미지 않는다. `--resume`은 `T-OP-08`의 정본 선행이 모두 `MERGED`될 때까지 `T-OP-08`을 `SKIPPED`(`collection_handoff_hold: true`)로 보류하고, `T-OP-08`이 `NEW`이거나 보류 중일 때 모두 `NO_DIFF` 선행을 차단 사유로 보고하며 `NO_DIFF`가 남아 있는 동안 보류를 해제하지 않는다. 미해결 감리는 수정·병합(`MERGED`)하거나 운영자가 명시적으로 처분해야 하며, 이미 `main`에서 해소됐거나(`audit1-sources-yml-vars-via-env`의 `sources.yml` `vars.*` → `env:` 반영) 운영자가 처분한 비정본 감리 간선만 `--retire-final-dep <ID>`로 `T-OP-08`의 `deps`에서 명시적으로 은퇴시킬 수 있다. 은퇴된 간선은 `program.json`의 `retired_final_deps`에 기록되며 원래 노드와 `state/` 기록은 보존한다. `tasks.json` 정본 과제(`T-OP-07`·`T-CT-09`·`T-KN-14`·`T-CT-07` 등), `DEC-*` 관문, `owner-*` 지시는 `--retire-final-dep`로 제거할 수 없다(exit 2).

저장소 루트에서 기존 계획의 후보를 생성·검사한다. 운영 계획에 `T-CT-09`·`DEC-CANON-T-CT-09`가 빠져 있으므로 첫 후보 생성에는 `--supervisor`를 함께 넘긴다. `--emit` 없이 검사하면 이관할 ID를 출력하고 1을 반환하며, `--supervisor` 없이 누락 정본 선행이 있는 계획을 검사·변환하면 2로 중단한다. 생성된 후보의 재검사(`--supervisor` 없이 실행) 결과는 0이어야 한다. [감독자 계획 변환 도구](../../tools/project_collection_plan.py)

```sh
mkdir -p target
plan=/workspace/onjeon-run/program.json
python3 -I tools/project_collection_plan.py --emit --supervisor /workspace/onjeon-run/onjeonloop.py "$plan" > target/collection-program.json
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
2. 감독자를 **재기동하기 전에** `T-DT-04`에 기존 PR이 기록돼 있으면 그 PR·브랜치를 재개할 수 있는지 확인하고(2026-12-01 기록은 PR #144), 아래 `--resume` 명령을 실행한다. 2026-12-02 운영 상태처럼 `T-DT-04`의 `PARKED` 상태에 운영자가 등록한 `agy_requeue` 항목(`order=35, to=REVIEW, pr=144`)이 있으면, `--resume`은 `onjeonloop.py`의 `agy_promote()`가 순서·동시 실행 한도(`AGY_WAVE`)와 `agy_fix` 실행기로 승격할 수 있도록 해당 상태 파일을 건드리지 않고 대기 사유만 보고한다. 동시에 `T-OP-08`의 정본 선행(`T-OP-07`·`T-KN-14`·`T-CT-07`·`T-CT-09` 등) 가운데 미병합 과제가 남아 있으면 `T-OP-08`을 관리형 `SKIPPED` 보류(`collection_handoff_hold: true`)로 기록해 `final: true`가 `SKIPPED` 리허설을 통과시키지 못하게 한다. 도구는 감독자의 `state/daemon.lock`을 획득하고 설치된 계획을 다시 검사한 뒤 상태 파일을 건별로 원자적으로 교체한다.

   ```sh
   python3 -I tools/project_collection_plan.py --resume /workspace/onjeon-run
   ```

3. `requeued as`로 보고된 과제를 감독자의 정상 발주로 재개한다. 도구는 T-DT-03~06·T-OP-05·T-OP-07에서 시작해 선행 차단으로 SKIPPED된 과제와 그 선행을 따라가고, `T-OP-08`에 대해서는 정본 선행(`T-OP-07`·`T-KN-14`·`T-CT-07`·`T-CT-09` 등)의 하위 복구와 `NO_DIFF` 선행 차단을 함께 점검한다. 일반 과제는 직접 선행이 모두 MERGED일 때 재등록한다. PARKED 상태의 자동 재등록 대상은 `agy_requeue`·`agy_used`·`pre_collection_handoff`가 없는 이관 전 T-DT-04로 한정한다. 기존 PR은 `REVIEW`와 `force_fix`로 이어가고 기존 이슈·PR·head·base를 사용한다. PR이 없는 과제는 `NEW`로 복귀한다. 소진 횟수·리스·재시도·캐시를 초기화하고 원래 상태 전체를 `pre_collection_handoff`에 보존하며 `hist` 끝에 재등록을 기록한다. `agy_requeue`가 이미 걸린 `T-DT-04`는 감독자 기동 뒤 `agy_promote()`가 최신 이관 계약이 반영된 `T-DT-04` 노드로 승격한다. `T-OP-08`은 정본 선행 중 하나라도 미병합이면 `held as SKIPPED`(`collection_handoff_hold: true`)로 유지하며, 감독자가 `T-OP-08`의 `final: true`를 그대로 보므로 복구 기간 중 실행되는 `run_pending_audit()`의 새 감리 노드도 모두 `T-OP-08.deps`에 자동 연결된다.
4. `blocked`는 계획에서 빠진 정본 선행, `agy_requeue` 대기 또는 별도 리뷰에서 PARKED된 과제, `T-OP-08`의 `NO_DIFF` 감리 선행, 결정 대기 등을 보고한다. 2026-12-02 상태에서는 `T-DT-04`·`T-KN-04`·`T-KN-13`의 `agy_requeue` 처리(또는 리뷰 해소)와 두 `NO_DIFF` 감리(`audit1-sources-yml-vars-via-env`, `audit8-gitignore-secret-patterns`)의 해결·처분이 필요하다. 기존 운영 계획의 `PARKED` 감리(39건, 예: `audit8-compose-image-digests`)와 `DECISION_REQUIRED` 감리(12건, 예: `audit6-d04-token-vs-gate`)는 `T-OP-08`이 `final: true`를 유지하므로 이전 최종 노드 동작과 동일하게 수용되며 별도의 은퇴 없이 `T-OP-08`을 차단하지 않는다(단 `agy_requeue`로 승격돼 `REVIEW` 등 활성 상태에 들어간 감리는 완료될 때까지 `T-OP-08`이 대기한다). 운영 계획에 Audit 8의 S1 선행(T-OP-02 → T-KN-06·T-OP-10)과 상위 계약 선행(T-AP-02 → T-CT-08, T-KN-05 → T-CT-10)을 각 계획 담당자가 반영해야 한다. 새 후보의 노드·간선을 참조하고 T-CT-08의 DEC-CANON-T-CT-08·DEC-D-15 관문을 적용한다. [S1 선행 계약과 검증](../../tools/evidence/audit8-t-op-02-prereqs/README.md)
5. 선행이 병합되는 차례마다 감독자를 멈추고 같은 명령을 다시 실행한다. T-KN-04의 병합 이후 도구가 T-TW-03과 T-KN-07의 자동 SKIPPED를 각 순서대로 복구한다. T-KN-13의 병합 뒤에는 `T-KN-14`도 복구한다. T-DT-05는 T-DT-04와 T-KN-07 등의 병합 뒤, T-DT-03은 정본 S1 선행과 T-OP-02 병합 뒤에 재등록한다. T-OP-05·T-OP-07도 자신의 선행 병합 뒤 재등록하며, `T-OP-08`은 모든 정본 선행(`T-OP-07`·`T-KN-14`·`T-CT-07`·`T-CT-09` 등)이 `MERGED`될 때까지 보류를 유지한다. 모든 정본 선행이 `MERGED`된 뒤에도 `T-OP-08`에 `NO_DIFF` 감리 선행이 남아 있으면 `--resume`이 보류를 유지하고(설령 `NEW`여도 감독자가 발주하지 않으며) 해당 항목을 안내하므로, 미해결 감리는 수정·병합하고 이미 해소·처분된 비정본 감리 간선은 아래와 같이 명시적으로 은퇴시킨 뒤 `--resume`으로 `T-OP-08`의 보류를 `NEW`로 해제한다. 해제 이후에는 활성(`NEW`·`BUILT`·`REVIEW`) 선행과 이후 `run_pending_audit()`가 자동 추가하는 새 감리가 모두 끝난 뒤 감독자가 `T-OP-08`을 발주한다. 이미 재등록한 상태·병합 기록·수동 SKIPPED·대기 중인 `agy_requeue`는 보존한다.

   ```sh
   python3 -I tools/project_collection_plan.py --emit --retire-final-dep audit1-sources-yml-vars-via-env "$plan" > target/collection-program.json
   python3 -I tools/project_collection_plan.py target/collection-program.json
   ```

새 상태 디렉터리에서 시작할 때는 검증된 새 후보를 설치한 뒤 첫 기동 전에 `--resume <RUN_DIR>`로 `T-OP-08` 보류를 초기화하면 도중에 정본 선행이 `SKIPPED`·`PARKED`돼도 `T-OP-08`이 먼저 발주되지 않는다. 새 상태의 정본 과제는 처음부터 NEW이며 동일한 CRAWL-14 수락 조건을 갖는다. 두 경로 모두 설치된 파일을 읽는 `ensure_program()`으로 이어진다. 독립 CRAWL 시리즈를 주입하던 `add_crawler_nodes.py` 단계는 폐기한다.

## 이관 검증

2026-12-02 재검증에서 운영 계획 사본 1,644개를 `--supervisor` 없이 검사하면 누락된 `T-OP-08` 정본 선행(`T-CT-09`)을 보고하고 종료 코드 2로 중단했다. `--emit --supervisor /workspace/onjeon-run/onjeonloop.py`로 생성한 후보는 실행 목록 1,641개(`DEC-CANON-T-CT-09`·`T-CT-09` 2건 추가, 미완료 CRAWL 5건 은퇴)와 보존 목록 5개였다. 모든 원본 ID가 남았고 보존된 다섯 정의는 원본과 일치했다. 실행 목록에서 바뀐 정의는 새로 가져온 `DEC-CANON-T-CT-09`·`T-CT-09`, 네 정본 소유 과제(`T-OP-05`의 `tools/drills/**` 포함), 그리고 `T-OP-08`(`CRAWL-13-runbook` 제거, `T-CT-09` 간선 복원, `final: true` 유지)이었다. 설치된 감독자 소스(SHA-256 `598f2ae2f274230f2e5ac690ea540d9072fb4452ebab9f69dac5057fd385e797`)로 생성한 새 후보는 91개(빌드 68·결정 23)였고, 두 후보 모두 `--supervisor` 없는 재검사에서 0을 반환했다. 실제 운영 계획·상태 사본(실제 `PARKED` 감리 39건·`DECISION_REQUIRED` 감리 12건·`NO_DIFF` 감리 2건 포함)의 임시 디렉터리 모의에서도 `--resume`이 `T-DT-04`의 `agy_requeue`를 보존하고 `T-OP-08`을 `SKIPPED` 보류로 전환했으며, 모든 정본·활성 선행 병합과 `audit1` 은퇴·`audit8` 병합 뒤 39건의 `PARKED`와 12건의 `DECISION_REQUIRED` 감리를 그대로 둔 채 `T-OP-08`을 `NEW`로 해제했고, 해제 뒤 `run_pending_audit()`가 추가한 `audit45-live-sim-new-audit`가 `T-OP-08.deps`에 자동 연결돼 `NEW`인 동안 발주를 막고 `MERGED` 뒤 `T-OP-08`이 발주됨을 확인했다.

아래 회귀 시험은 설치된 감독자 소스의 사본과 임시 설정·상태를 사용한다. 기존 그래프에서 CRAWL-03·14가 발주 가능함을 확인했고, `T-CT-09`가 빠진 기존 계획은 `--supervisor` 없이 거부되며 `--supervisor`로 `DEC-CANON-T-CT-09`·`T-CT-09`를 가져온 뒤 재검사 0을 반환했다. 이관 뒤 미완료 다섯 CRAWL 과제는 모두 발주 목록에서 빠졌다. 새 계획의 T-DT-04는 O19가 NEW여도 T-DT-01·T-OP-09가 MERGED이면 발주할 수 있었다. T-DT-05 → T-DT-04 등 정본 간선이나 `T-OP-08 → T-CT-09`·`T-CT-09 → DEC-CANON-T-CT-09` 간선을 빼거나 `T-OP-05`의 `tools/drills/**`, `T-OP-08`의 `final: true`를 되돌리거나 미연결 `audit45-*` 노드를 추가한 후보는 검사에서 이관 필요로 판정됐고 변환으로 복원됐으며, `T-OP-08` 외 노드의 `final: true`는 종료 코드 2로 거부됐다. 기존 계획의 옛 T-DT-04 통합 수락 조건도 어댑터 조건으로 교체됐다. 운영자의 `agy_requeue`가 걸린 `T-DT-04`(`order=35, to=REVIEW, pr=144`)는 `--resume`이 상태 파일을 바꾸지 않고 보존했으며, 감독자의 `agy_promote()`가 `REVIEW`·`agy_fix=True`로 승격해 일반 `force_fix`가 아닌 `agy_fix` 경로로 발주함을 확인했다(`why` 유무 양쪽 모두 검증). `--resume`은 `T-OP-07`·`T-DT-05`·`T-OP-05`가 `SKIPPED`인 상태에서 `T-OP-08`을 `SKIPPED`(`collection_handoff_hold: true`)로 보류해 다른 모든 선행이 `MERGED`여도 `T-OP-08`이 발주되지 않았고, `T-OP-07`이 `NEW`·`REVIEW`·`SKIPPED`·`PARKED`·`DECISION_REQUIRED`이거나 `T-CT-09`가 `NEW`인 동안 `T-OP-08`을 해제·발주하지 않았다. 복구 회귀는 `T-KN-04`의 별도 리뷰 병합을 모의한 뒤 `T-TW-03`·`T-KN-07`·`T-OP-10`·`T-OP-02`·`T-DT-03~06`·`T-OP-05`·`T-OP-07`을 순서대로 재등록·모의 병합했으며, `T-OP-05` 단계에서는 임시 Git 저장소에서 이관 전 노드가 `guard()`에서 `tools/drills/` 경로로 거부되는 반면 이관된 `T-OP-05`는 `guard()`와 `local_tests()`(`circuit_breaker.sh`·`rollback.sh`·`test_crawler_runbook.py` 모두 `rc=0`)를 통과함을 확인했다. `T-OP-07`·`T-CT-09` 병합 뒤에도 `NO_DIFF` 상태인 두 감리 선행(`audit1-sources-yml-vars-via-env`, `audit8-gitignore-secret-patterns`)이 남아 있으면 `--resume`이 `T-OP-08` 보류를 유지하고 두 차단 항목을 안내했으며(`NEW` 상태에서도 감독자가 발주하지 않았다). `--retire-final-dep`로 정본 과제(`T-CT-09`·`T-OP-07` 등)·`DEC-*`·`owner-*`를 제거하려는 시도는 종료 코드 2로 거부됐고, 해소된 `audit1-sources-yml-vars-via-env`만 명시적으로 은퇴시킨 뒤 미해결 `audit8-gitignore-secret-patterns`를 병합(`MERGED`)하자 `PARKED`(`audit8-compose-image-digests`)·`DECISION_REQUIRED`(`audit6-d04-token-vs-gate`) 감리가 그대로 남아 있어도 `--resume`이 `T-OP-08`을 `NEW`로 해제했다. 해제 뒤 설치된 감독자의 `run_pending_audit()`를 모의 실행해 새 감리 `audit45-late-security-gap`이 `T-OP-08.deps`에 자동 추가되고 재검사 0을 통과하며 `NEW`인 동안 `T-OP-08` 발주를 막음을 확인했고, `audit45-late-security-gap`과 `agy_promote()`로 승격돼 `REVIEW` 중이던 `audit1-decisions-o01-close`가 `MERGED`되자 `PARKED` `audit8-compose-image-digests`와 `DECISION_REQUIRED` `audit6-d04-token-vs-gate`를 유지한 채 감독자가 `T-OP-08` 빌드에 진입했다. 미대기 이관 전 PR의 `force_fix` 진입, `agy_used` 소진 뒤 재반복 방지, 수동 `SKIPPED` 보존, 원본 이력 보존, 재실행 시 변경 0건, 감독자 잠금 중 변경 0건도 확인했다. [이관 회귀 시험](../../tools/tests/test_collection_plan_handoff.py)

`python3 -I tools/ci/check_bootstrap.py --strict-paths`에서 `T-OP-05`와 수집 이관 관련 과제의 `BOOT-PATH` 위반은 0건이었다(무관한 기존 참고 4건: `T-OP-00`, `T-AP-03`, `T-AP-05`).

```sh
ONJEON_SUPERVISOR=/workspace/onjeon-run/onjeonloop.py python3 -I -m unittest discover -s tools/tests -p test_collection_plan_handoff.py -v
```

설치된 감독자를 포함한 인계 회귀 22건과 CI 검사기 시험 21건이 통과했다. 전체 Python 도구 시험 1,916건(생략 6건·실패 0건), 실행기 검증 84건, Rust 작업 공간·독립 순서 2건·시나리오 API 4건·온톨로지 4건이 통과했다. 설계 명세 검사는 기계 검사 47/47·존재 검사 72/72였고, 데몬 모의 검사와 정적 검사(`check_deps`·`check_leak`·`check_skeleton`·`check_product_purpose`·`blueprint_status`·`registry_check`·`vocab_check`)도 모두 통과했다. CRAWL-14의 작업별 수락 시험은 해당 과제의 후속 산출물이다.

T-DT-03의 CRAWL-10 인계 시험은 합성 원문에서 버전 CSV를 생성하고 다시 읽는다. 담보별 원문 SHA-256, 쪽 3·4·5, 금액, 검토 상태와 추출기 버전·파일 해시를 대조했다. 잘못된 원문 해시·쪽·추출기 버전을 각각 주입하면 같은 시험이 실패했다. 후속 `services/docproc/tests/test_table_restoration.py`는 T-DT-03 구현 시 제출할 수락 시험이다. 이 행을 입력으로 셀 좌표와 불확실성 보류를 검증해야 한다. [합성 원문](../../tools/tests/fixtures/crawler/sample_table.txt) · [버전 CSV 시험](../../tools/tests/test_crawler_tables.py) · [T-DT-03 작업 계약](../blueprint/proposals/설계검토_결과/tasks.json)

[예약 실행 음성 시험](../../services/collect/ops/test_scheduled_launcher.sh)은 임시 경로에 `state/ENABLE_EXECUTE`를 만들고 `network_enabled=true`와 `ONJEON_CRAWLER_ALLOW_NETWORK=1`을 설정한 뒤 실제 예약 실행 진입점을 호출한다. 모의 수집기가 받은 명령은 `run --loop --dry-run`과 픽스처 경로였고 네트워크 허용 값은 0이었다. 같은 시험에서 진입점 사본을 표식만으로 `--execute`를 넘기는 이전 규칙으로 바꾸자 종료 코드 1로 실패했다. 현재 병합된 원본 보관 CLI에는 아직 `run` 하위 명령이 없다. T-DT-05에서 수집 실행기와 시작·watchdog 스크립트를 연결한 뒤 두 시작 경로 모두에서 이 음성 조건과 복구를 검증한다. 실데이터 열거 증거는 O19 뒤 T-DT-04에서 제출한다.

T-OP-08은 09 대응표의 실제 증거와 원장으로 판정한다. P01~P03은 open이다. P02의 확보 분자에는 원본 보존·구획 추출·승인된 판 연결이 모두 필요하다. 범위나 제품 완료 증거 자체를 바꾸려면 ADR-0019의 변경 절차를 따른다. [09 제품 목적 대응표](../blueprint/proposals/설계검토_결과/09_제품목적_대응표.md) · [출시 판정기](../../tools/release_readiness/README.md)
