# 데몬 모의 작업 도구 (T-OP-00, dry_run)

`daemon_rules.json`을 데이터로 읽어 05 §5의 M1~M44를 공용 전이·검증 코어(`core/`)로 실행하고, 시나리오마다 기대 전이와 실제 전이를 나란히 보여 준다. 개발 도구다. 출시 완성품의 일부가 아니고(09 §5), 완료가 가동 승인이 아니다.

```sh
python3 -I tools/daemon/dry_run.py --rules docs/blueprint/proposals/설계검토_결과/daemon_rules.json \
  --tasks tools/daemon/mock_tasks.json --scenario all [--report <경로>.json] [--quiet] [--require-all]
python3 -m unittest tools/tests/test_daemon_dry_run.py
python3 -I tools/daemon/static_checks.py
python3 -m unittest tools/tests/test_daemon_static_checks.py -v
```

`--scenario`는 `all`, M 번호(`M41`), 또는 필수 시험 ID(`restart-ttl-expired-no-resend`)를 받는다. 하나라도 기대와 다르거나 시나리오가 예외로 멈추면 종료 코드는 1이다. 실행 기록과 보고서는 `reports/`에 있다. `reports/dry_run.log`가 보고서이고, 통과한 검사도 기대·실제 열(전이 열 포함)을 줄이지 않고 다 적는다. JSON이 필요하면 `--report`로 만든다. `--require-all`을 주면 실행한 시험 ID가 T-OP-00 필수 시험 ID 33개(`mock_tasks.json` `t_op_00_required_test_ids`)와 정확히 같아야 종료 코드 0이다. 빠진 ID(실행하지 않은 시험 ID), 목록에 없는 ID(필수 목록에 없는 시험 ID), 두 번 이상 나온 ID(두 시나리오가 같은 ID를 쓰거나 목록에 두 번 적힌 것)를 요약에 적고, 하나라도 있으면 1이다(`dry_run.coverage`, audit2-daemon-coverage-reverse). STATIC과 시험 ID가 `-`인 시나리오는 세지 않는다.

검사가 0개인 시나리오는 실패한다(`--require-all` 없이도 적용). 설계 검사 `spec_check.py`의 G12b는 정본 `tasks.json`의 T-OP-00 필수 ID와 두 소스의 등록 목록·함수 정의·모의 목록을 대조하며 누락·미등록·중복·읽기 오류를 거부한다. 함수 존재는 실행 성공 증명이 아니므로 CI `design-specs`에서도 `--scenario all --require-all`을 실행한다. `Coverage`는 정본 33개와 실제 실행·unittest 연결을 검증하고, `CoverageBothWays`·`test_daemon_required_test_coverage.py`는 각 ID 삭제·함수 삭제·빈 함수 변이를 검사한다. [Audit 3 증거](../evidence/audit3-daemon-required-test-coverage/README.md).

설계 묶음의 `검증/실행로그_dry_run.txt`는 현재 전체 실행의 `--quiet` 출력이며 전체 기대·실제 값은 `reports/dry_run.log`에 있다. `Coverage.test_dry_run_reports_all_required_ids_run`이 이 요약 로그를 현재 실행 출력과 대조한다. STATIC의 검사 수는 정적 검사 13개와 설명 키 변조·삭제 비교 2개를 합친 15개다.

## 구성

| 경로 | 내용 |
|---|---|
| `core/` | 공용 코어. 표준 라이브러리만 쓰고, 바깥 세계는 `core/ports.py`의 어댑터 인터페이스로만 만난다. 모의 분기 문자열이 없다(정적 검사). 실제 실행기(T-OP-09)는 어댑터만 바꿔 같은 코어를 부른다 |
| `core/rules.py` | `core_contract.reads`로 만든 규칙 뷰. 설명 키(`when` 문장·`note`·`_*`)는 버린다. 읽기 목록 밖의 값은 `OUTSIDE_READS` 네 개뿐이고 모두 명세 공백 G51로 보고한다 |
| `core/transition_engine.py` | `transitions[]`의 `cond`·`guard`·`side_effects`·`return_code`·`on_cond_fail`·`noop_event`, `noop_rules`, 가드 `on_fail` |
| `core/gate_evaluator.py` | 구조화 술어 평가, `result_scope_valid`의 변경 경로 정규화·허용/금지 범위 검사, PR 본문 필드의 `has_fields` 검사 |
| `core/effects.py` | 부수 효과 id별 처리. 어떤 id를 어떤 순서·인자로 실행할지는 데이터다 |
| `core/lease.py` | `issue_lease`(세대를 바꾸는 유일한 곳), 임대 잠금, `lease_guards`, outbox 발송·재발송(sent 표시는 compare-and-set) |
| `core/fencing.py`, `core/envelope_validator.py` | `accept_envelope`, `fenced_write`, `validate_instruction`, 지시 봉투 작성, 수신 측 검증 |
| `core/handoff.py`, `core/recovery.py` | 인계 단계와 실패 처리, 재시작 복구, 정상 만료, 상태 손상 |
| `core/secret_scan.py` | 비밀값 패턴의 네 검사 지점. 일치한 문자열은 기록하지 않는다 |
| `core/observation.py` | CI·PR·리뷰·감리·병합 관측·결정 기록·선행 과제. 아래 "관측 계층" 참고 |
| `mock_adapters.py`, `mock_env.py` | 가상 시계, 메모리 저장소, 모의 빌더(수신 측 검증, `real_data_allowed`에 따른 단계 실행), 모의 Git(트리 OID 모델, `(task_id, base_sha, head_sha)`별 PR 실제 diff 레지스트리), 모의 리뷰어. 네트워크·CLI·실제 저장소·모델 호출 없음 |
| `mock_tasks.json` | 시험 전용 fixture(`origin=fixture`, `fixture_only=true`). 모의 과제(T-MOCK-*)와 모의 빌더(이름·실행기·계열). 규칙의 수치(ttl_s·heartbeat_s·max_attempts 등)는 두지 않는다(G01). 과제 `limits`(max_wall_s·max_retries)는 확정되지 않은 초안 기본값을 따라 쓴 fixture 값이고 제품 값이 아니다(G47) |
| `scenarios.py`, `scenarios_flow.py`, `bench.py` | M26·M28~M30·M33~M44(임대·봉투·재시작·인계)와 M1~M25·M27·M31·M32(큐에서 병합 관측·정기 감리까지, 중단·권한) |
| `static_checks.py` | 병합 API·네트워크·CLI·벽시계·스케줄러·두 번째 해시·모델 식별자·비용 상한이 없음, 세대 대입은 `issue_lease` 안에서만 |
| `spec_gaps.py` | 명세 공백 목록과 코어가 택한 해석 |

비밀값 검사는 R2/S3/AWS 자격 대입, JSON 토큰, 짧은 패스워드, AWS AKIA·ASIA,
GitHub ghp_·gho_·ghu_·ghs_·ghr_·github_pat_, sk- 키, SendGrid, PGP, URL 자격 정보, 40자리 AWS 키, Authorization Bearer와 Cloudflare·Slack·개인키 형식을 검사한다.
JSON 패스워드와 Authorization 대입의 콜론 앞뒤에는 줄바꿈이 올 수 있다.
텍스트 검사에 일치가 없으면 JSON 객체·배열·문자열을 디코딩해 이스케이프 없는 문자열까지 확인한다.
같은 이름의 키가 반복되어도 각 대입을 검사한다.
보존 스캔에서 Python 파일의 `password = config.password` 형태와 생성된 Rust 필드, Dart 직렬화 참조,
TypeScript 파서의 패스워드 필드 읽기를 경로와 구문으로 구분한다. 따옴표 없는 설정 파일의 짧은
패스워드에서 점, 괄호, 대괄호와 공백이 아닌 유니코드 문자도 탐지한다.
보존 스캔은 정지 확인에서 마지막으로 스테이징한 트리의 Git blob 전체를 파일별로 읽는다.
검사를 통과한 트리 OID를 기록하고 보존 커밋에 그대로 전달한다. 디코딩한 JSON의 키와 값은
반복 순회로 검사한다. blob 읽기 시간 초과와 JSON 깊이 한도로 검사를 마치지 못한 경우에는 정지 확인을 재시도한다.
정지 확인과 커밋 직전에는 임대 기준 커밋 이후의 로컬 이력을, 푸시 직전에는 복구한 경우까지
실제 WIP 커밋의 트리와 이력을 검사한다. 커밋 헤더·메시지·패치와 새 blob을 확인하므로 이후에 삭제된
비밀값도 R-10으로 중단한다. UTF-16·UTF-32와 직렬화된 JSON 문자열도 검사한다.
봉투와 저널은 중첩 객체의 문자열 키와 값도 검사한다.
저널에서 탐지한 키는 해당 항목을 제거하고, 탐지한 값은 가림 표기로 바꾼다.
펜싱 검사에서 기록만 하고 거부한 봉투의 ID는 탐지 건수와 함께 가려 기록한다. 이전 임대의 R-11 거부 후에도 현재 임대가 계속된다.
`excludes`는 깊이와 무관한 파일명 glob이며 대소문자를 구분하지 않는다.
끝이 `/`인 패턴은 디렉터리 구성요소를 제외하고, `.env`와 `.env.*`는 로컬·운영 변형을 제외한다.
32/64자리 hex는 `*_ACCESS_KEY_ID`·`*_SECRET_ACCESS_KEY` 같은 R2/S3/AWS credential 이름 바로 뒤에서와
자격 이름 없이 홀로 있는 값 모두에서 탐지한다. 다만 `checksum`·`sha256`·`content_hash`·`tree_hash`
같은 digest 이름에 **바로 대입된 값**만 일반 해시로 보고 제외한다. 같은 줄의 다른 digest 필드는
다른 값의 탐지를 막지 않는다(예: `{"sha256": "<digest>", "value": "<key>"}`).
봉투와 저널에서는 digest 필드의 문자열 값 전체가 32/64자리 hex일 때 해당 일치만 제외한다.
40자리 Git OID와 인접 영숫자에 포함된 부분 문자열도 제외한다.
실제 형식의 합성 corpus 회귀는 `python3 -m unittest tools/tests/test_daemon_secret_scan.py -v`로 실행한다.
T-OP-09 CLI는 선택된 규칙이 corpus를 모두 탐지하고 비밀이 아닌 경계 값을 하나도 탐지하지 않는지
(빈 패턴·모두 일치 패턴 포함) 시나리오·원격 준비 전에 확인하고 실패 시 종료한다.
[Audit 9 검증 기록](../../docs/blueprint/audits/2026-12-07_daemon_secret_scan_gaps.md)은 개발 도구 범위다.

정상 만료는 `state_integrity.normal_expiry.events_by_state`의 상태별 사건이 구조화된 `events` 목록과 현재 상태의 전이 행에 모두 있을 때 선택한다. `core_contract.reads`는 정상 만료의 `detect`·`events_by_state`·`events`를 명시하며 설명 문장(`path`·`outbox`·`next_lease`)은 코어 뷰에 넣지 않는다. [Audit 1 수정·검증 증거](../../docs/blueprint/audits/2026-10-26_daemon_recovery_structured_events.md).

`* → returned`(`unmapped_condition`) 두 행은 cond `task_state.state not_in [done, cancelled]`로 종료 상태(나가는 행이 없는 두 상태)를 뺀다. 그 상태의 표에 없는 사건(다시 전달된 `pr_merged_observed`·병합 관측 등)은 `noop_rules`가 `event_after_terminal_state`로 기록만 하므로 done 과제가 반송되어 후속 과제를 막지 않는다(`TerminalStatesIgnoreUnmapped`, M19). [Audit 2 수정·검증 증거](../../docs/blueprint/audits/2026-10-27_daemon_wildcard_from_terminal.md).

`merged → audit_queued`와 `merged → done`(`impl_counter_incremented`)은 cond `event.docs_only != true` / `== true`로 배타다. 관측 계층은 docs-only 판정을 사건의 `docs_only`로 넘길 뿐이고 목적지는 행의 cond가 고른다. 판정은 실제 diff만 본다: 변경 경로가 모두 `docs/**` 아래이고 즉시 감리 경로가 하나도 없을 때만 docs-only다. 라벨 `docs-only`는 기록만 하고 신뢰하지 않으며, diff를 알 수 없거나 비어 있으면 구현 PR로 세어 감리를 거친다(audit6-daemon-scope-from-real-diff). 호출자가 목적지를 지정하는 경로(`to`)는 없앴다(`DocsOnlyLandingCond`, M23). [Audit 2 수정·검증 증거](../../docs/blueprint/audits/2026-10-27_daemon_docs_pr_never_done.md).

`handle_event`(봉투 없이 들어오는 사건의 입구)는 `core_contract.operations.handle_event`를 읽는다. `routes`의 사건은 검사 연산으로 보내고(`fence_violation`→accept_envelope, `push_requested`·`pr_update_requested`→fenced_write, `daemon_restart`→재시작 복구), `without_envelope` 허용 목록의 사건만 전이표에 닿는다. 그 밖의 이름(`result_*`·`switch_signal`·`first_heartbeat`·`heartbeat`, 코어가 스스로 내는 `envelope_invalid`·`unmapped_condition`·`state_corrupted`, 모르는 이름)은 `envelope_rejected_invalid`(R-13)로 기록만 하고 상태·임대는 그대로다. 봉투 사건은 `submit_envelope`(accept_envelope의 임대·토큰·중복·만료 검사)로만 들어온다. 목록이 사건 목록 밖의 이름을 담거나 routes와 겹치면 코어가 시작하지 않는다(`HandleEventFencing`, M17). [Audit 2 수정·검증 증거](../../docs/blueprint/audits/2026-10-27_daemon_handle_event_fencing.md).

`result_*` 사건을 `without_envelope`나 `routes`에 등록한 규칙도 시작 시 `SpecGap`으로 거부한다. 결과 보고는 `submit_envelope(task_id, "result", envelope)`를 통해서만 처리하며, 완전한 결과 봉투를 일반 사건의 payload에 넣어도 거부한다. 임대 없는 building 과제의 상태 보존·정상 봉투 수락·같은 봉투의 중복 거부와 규칙 변이를 `HandleEventFencing`에서 검사한다. [Audit 3 보강·검증 증거](../../docs/blueprint/audits/2026-10-28_daemon_handle_event_envelope_bypass.md).

결과 봉투의 범위와 PR 본문은 `accept_envelope.checks_in_order`의 `result_scope`·`pr_body_fields`가 강제한다. 기존 필수 필드·임대·중복·만료 검사 뒤, 비밀값 검사(`preserve_manifest.secret_patterns.scan[result_envelope].after_check = current_lease_rules`)를 먼저 실행한다. 그 뒤 `gate_evaluator.paths_within_scope`가 `touched_paths` 목록의 각 경로를 정규화하고 허용·금지 경로와 정본 승인 예외를 검사한다. 자료형이 잘못된 목록도 R-01로 반송하고 PR 기록을 만들지 않는다. `pr_opened` 결과에는 `pr_body` 사전이 필요하다. 필수 키는 규칙의 `pr_body_required_fields`(`task_id`, `authors`, `target_sha`, `test_log_ref`)이며 값은 공백 아닌 문자열 또는 그러한 문자열의 비어 있지 않은 목록이다. 누락·빈 값·다른 자료형은 R-09 `envelope_rejected_invalid`로 기록하고 상태·임대·inbox_seen을 유지하므로 같은 작성자가 같은 봉투 ID로 보완할 수 있다. 비밀값 패턴도 함께 있으면 R-10이 우선하여 임대를 폐기하며 봉투를 inbox_seen에 넣지 않는다. 옛 임대·만료·중복·필수 필드 오류의 기존 우선순위는 유지한다. after_check가 누락되거나 검사 ID를 유일하게 가리키지 않으면 시작을 거부한다. `building → pr_open`의 `cond`도 범위·본문 검사를 다시 평가한다. 모의 빌더와 실행기 검증용 어댑터는 이 필드 사전을 합성하며, 코어는 실제 Git 호스트의 PR 본문 조회·인증을 하지 않는다. [Audit 3 수정·검증 증거](../../docs/blueprint/audits/2026-10-28_daemon_gate_touched_paths.md).

PR 기록의 범위(`changed_paths`)는 빌더의 신고가 아니라 Git 어댑터의 실제 diff에서 온다(audit6-daemon-scope-from-real-diff). `Git.changed_paths(task_id, base_sha, head_sha)`는 `merge-base(base, head)..head`의 실제 변경 경로이고 rename은 삭제+추가로 봐서 두 경로 모두 범위에 든다. PR 기록을 만들 때, 같은 PR을 다시 보고할 때, head가 바뀔 때 다시 읽는다. 신고(`touched_paths`)는 diff와 다르면 진단(`pr_claimed_paths_differ`)으로만 남는다. diff를 계산할 수 없으면(`QueryUnavailable`, 잘못된 자료형, 안전하지 않은 경로) `diff_unavailable`을 세우고 닫힌 쪽으로 실패한다: 즉시 감리 필수, docs-only 아님(`pr_diff_unavailable` 진단). 모의 Git은 `(task_id, base_sha, head_sha)`별 실제 diff 레지스트리를 갖는다(`set_diff`는 시험이 심는 참값, `ensure_diff`는 모의 빌더가 아직 없을 때만 합성). 실제 실행기는 객체 저장소를 공유하는 클론에서 `git merge-base`·`git diff --name-only --no-renames -z`로 계산한다. `audit_triggers.immediate_audit_paths`에 `tools/daemon/**`, `daemon_rules.json`(루트용), 정본 규칙 경로를 더해, 데몬이나 규칙을 고치는 PR은 `docs/**` 아래여도 docs-only로 감리를 건너뛰지 못한다(`ScopeFromRealDiff`, M23, R8). [Audit 6 수정·검증 증거](../../docs/blueprint/audits/2026-11-12_daemon_scope_from_real_diff.md).

`fenced_write`(`push_requested`·`pr_update_requested`)도 `inbox_seen`을 검사한다. 필수 식별자 → 임대 일치 → 중복 → 활성·만료 → 데몬 경유 → 푸시 refspec 순서이며, 키는 `accept_envelope.idempotency_key_fields`의 기존 signal 종류를 쓴다. 코어는 두 사건의 `via`를 `daemon`으로 설정하고 푸시의 브랜치를 임대 기록에서 가져온다. 빌더가 이전 형식의 `branch`·`via`를 보내도 코어가 값을 설정한다. 푸시 SHA는 40자리 소문자 16진수 전체여야 한다. 잘못된 SHA나 누락된 임대 브랜치는 무효 봉투(R-13)로 거부하고 inbox_seen을 점유하지 않는다(`PushRefspecFencing`). 발송 시에는 내부 브랜치가 현재 임대와 일치하는지도 다시 확인한다. 외부에서 관측한 우회 쓰기는 `fence_violation` 신고로 처리한다(M28). 어댑터는 현재 임대를 다시 읽어 검증하고 임대 브랜치로 만든 refspec을 `--` 뒤에 전달한다(`PushRefspecAdapter`, `PushRefspecGit`). [Audit 8 검증 증거](../evidence/audit8-daemon-fenced-write-binding/README.md). 검사 통과 뒤 처리 키·`execute_write` intent·전이 기록을 같은 트랜잭션으로 커밋하고 원격 호출은 그 뒤 트랜잭션 밖에서 실행한다. 발송 직전 커밋된 상태 사본으로 중복 검사를 제외한 검사를 다시 평가한다. 그 전에 임대가 교체·종료·만료되었으면 원격 호출 없이 R-11로 거부한다. `PushRemote`는 요청의 `lease_id`와 일치하는 활성 자격만 사용하고, 시험 원격은 `pre-receive` 승인 뒤에도 `proc-receive`에서 현재 활성·미만료 임대와 브랜치를 검사한다. 과제별 잠금이 최종 검사와 실제 ref 변경을 같은 과제의 리스 변경 및 자격 회수와 직렬화한다. 전송과 ref 갱신은 전역 저장소 잠금 밖에서 실행한다. 임대 갱신만 하는 하트비트는 과제별 펜스를 사용하지 않으므로 푸시 중인 과제도 하트비트를 커밋할 수 있다. 만료나 비밀 검출처럼 임대 권한을 바꾸는 전이는 과제별 펜스를 얻은 뒤 최신 상태를 다시 검사한다. 수신 측에서 종료·교체·만료된 임대를 거부하면 R-11을 기록한다. 어댑터가 쓰기 적용을 확인한 경우 별도 트랜잭션으로 `execute_write` 효과 기록을 남긴다. PR API가 없는 시험 원격은 `written=false`를 반환한다. 롤백·커밋 실패에서는 원격 쓰기가 없고 같은 요청으로 재시도할 수 있다. 커밋 후 중단·원격 오류·완료 기록 실패에서는 처리 키가 남아 같은 요청을 다시 실행하지 않는다. 원격 성공 여부 대조·미발송 intent의 자동 복구나 exactly-once 전달은 구현하지 않았다(`FencedWriteDedup`). [Audit 3 수정·검증 증거](../../docs/blueprint/audits/2026-10-28_daemon_fenced_write_dedupe.md).

임대 발급 후보 전이가 있을 때 러너 버전과 Git 기준 SHA를 전역 잠금 밖에서 조회하고, 같은 조회 결과를 발급 판단에 사용한다. 이미 활성 임대를 가진 과제의 중복 발급은 두 조회 없이 기존 no-op을 기록한다. 재발급을 일으킬 수 있는 결과 봉투는 조회 전에 순서대로 검증하고, 최종 트랜잭션에서 다시 확인한다. 임대 상태·충돌·동시 임대 수는 발급 트랜잭션에서 확인한다. 임대 종료 전이는 정리 작업을 상태와 함께 커밋한다. 프로세스 종료·자격 회수·작업 트리 쓰기 금지는 전역 잠금 밖에서 적용한 뒤 완료를 기록한다. 중단된 작업은 재시작할 때 다시 적용하며, 수신 훅은 회수 대기 중인 자격도 거부한다. 인계 격리는 intent를 커밋한 뒤 대상 리스의 프로세스 종료·작업 트리 쓰기 금지·쓰기 자격 회수를 수행한다. 같은 인계가 `isolate` 단계에 있을 때 결과와 다음 단계를 한 번에 기록한다. 재시작 전이는 시도 및 정리 의도를 먼저 커밋한다. 자격 회수와 작업 트리 쓰기 금지는 잠금 밖에서 수행하고, 같은 인계가 유지될 때 전이와 완료 효과를 기록한다. 보존 커밋과 원격 ref 역시 잠금 밖에서 조회하고 현재 인계 기록과 일치할 때 결과를 반영한다. [Audit 9 검증 증거](../evidence/audit9-daemon-io-under-store-flock/README.md).

outbox 발송(`resend_outbox`)은 검사 트랜잭션 → 발송(트랜잭션 밖) → 표시 트랜잭션 순서다. 표시는 `core_contract.operations.resend_outbox.mark_sent`의 compare-and-set이다. 표시 트랜잭션에서 `checks[compare_and_set]`(`pending`)을 다시 평가해 참일 때만 `set`(status `sent`, sent_at `clock.now`)을 쓴다. 발송 중 만료·취소 뒤 재시작·손상으로 void된 행이나 다른 발송이 먼저 sent로 표시한 행은 그대로 두고, 진단 `outbox_not_pending_at_mark`와 결과 `not_marked`만 남긴다. 이미 나간 봉투의 임대는 끝났으므로 그 봉투로 온 보고는 R-11로 막힌다. 모의 발송기의 `during_send`(한 번만 실행되는 훅)가 발송과 표시 사이의 경쟁을 만든다. `mark_sent`가 없는 검사 id를 가리키거나, `set`에 status가 없거나, `on_conflict.writes`가 비어 있지 않으면 코어가 시작하지 않는다(`SendMarkCompareAndSet`, M41). [Audit 2 수정·검증 증거](../../docs/blueprint/audits/2026-10-27_daemon_envelope_sent_after_void.md).

시험 실패 재임대(`building → building`, `result_failed_tests`)는 결과를 센 뒤 3회 미만이고 가드가 거짓이면 행의 `on_cond_fail`로 `unmapped_condition → returned(R-03)`를 즉시 실행한다. 현재 임대를 revoked로 끝내고 프로세스·토큰·쓰기 자격을 회수한다. 결과 봉투·사용량·실패 카운터는 한 번 커밋되며 새 임대·지시는 없다. 재전달은 같은 세대의 duplicate이고, 복귀에는 `owner_resolved`가 필요하다. 3회째는 기존 R-06 행이 선택된다. 가드 자체의 `emit_event`(`instruction_envelope_valid` → `envelope_invalid`, R-13)는 행의 fallback보다 우선한다. [Audit 3 수정·검증 증거](../../docs/blueprint/audits/2026-10-28_daemon_failed_tests_stuck.md).

행에 `on_cond_fail`이 없고 거짓인 가드가 전부 `wait`이면 전이 엔진은 결과에 `guard_wait`를 단다. `engine._txn`은 그 사건의 트랜잭션 전체를 버린다(`core_contract.operations.issue_lease.on_guard_wait`, `transaction: rollback`). 카운터·`inbox_seen`·가드 평가가 만든 다음 세대 사용량 슬롯·결과 사용량(`usage_retry` 포함)은 남지 않는다. `keep_diagnostics`(`guard_failed`·`cond_not_met`)와 `guard_wait_rolled_back` 진단만 새 트랜잭션에 쓴다. 결과는 `accepted: false`, `reason: guard_wait`다. 실제 실행기의 파일 큐(`runner_verify/daemon_main.py` drain)는 이런 봉투를 inbox에 남겨 다음 drain에서 다시 넣는다. 계약에 rollback이나 필수 이름이 없으면 코어가 시작하지 않는다(`GuardWaitRollsBack`, M30). [Audit 2 트랜잭션 수정·검증 증거](../../docs/blueprint/audits/2026-10-27_daemon_guard_fail_partial_commit.md).

수신 봉투와 `fenced_write` 요청의 필수 식별자는 자료형도 검사한다(audit6-daemon-type-confusion).
`lease_generation`·`fencing_token`·필수 `attempt`는 정확한 `int`만 허용하며 `bool`·`float`·문자열은
R-13 `required_missing`으로 거부한다. 필수 `task_id`·`lease_id`·`envelope_id`는 공백 아닌 `str`이어야 한다.
거부된 입력은 상태·임대·`inbox_seen`·원격 쓰기를 바꾸지 않아 수정 재전송할 수 있다.
술어 `==`·`!=`도 자료형을 구분하며 목록·사전 안의 값까지 적용한다. 따라서 수신기 임대 검사도
`true`·`1.0`을 세대 `1`로 인정하지 않는다. 중복 키는 검증된 식별자로만 만들고 정상 키의 기존 형식을
유지하여 저장된 중복 방지 기록을 계속 쓴다. push·PR 갱신은 같은 `envelope_id`의 처리 키를 공유하므로
내용이나 사건 종류를 바꿔 재전송해도 재시작 뒤까지 한 번만 실행한다. 서로 다른 ID는 별도 요청이다.
[Audit 6 수정·검증 증거](../evidence/audit6-daemon-type-confusion/README.md).

## 관측 계층(명세 공백 G51~G55)

PR 이후 전이(전이표 43~85행)는 대부분 `cond`가 없다. `blocked→queued`(prereqs_satisfied)는 선행 과제와 시작 관문을 모두 `cond`로 코어가 평가한다: `prereq_tasks_in(post_merge_states) == true`(`core/observation.py`의 같은 함수, 읽기 목록 밖 `post_merge_states`는 `Rules.outside()`로만)와 `task.decision_gates.start subset_of task_state.decisions_recorded`. 관측 계층은 선행 과제가 찼을 때만 사건을 내며, 기록되지 않은 start 결정이 있거나 start가 목록이 아니면(null·누락) 과제는 `blocked`에 남고 `cond_not_met` 진단에 그 게이트가 남는다. 사건을 직접 넣어도 같다(`StartGateEnforcement`, [audit1-start-gates-enforcement](../../docs/decisions/audit1-start-gates-enforcement.md); 선행 과제 쪽은 `PrereqAndMergeGateCond`). 병합 관문도 merge_wait로 들어가는 행(review_approved·audit_pending → merge_wait의 ready·decision_pending, merge_wait 사유 갱신)의 `cond` `task.decision_gates.merge subset_of` / `not_subset_of task_state.decisions_recorded`다. 관측 계층이 사건을 고르고 행의 cond가 같은 관문을 다시 본다(audit2-spec-check-reads-prose-when). 어떤 사건을 낼지 정하는 규칙은 `when` 문장, `audit_triggers.immediate_rules[].rule`, `record_separation.merge_observation_fields._rule` 같은 문장이거나 읽기 목록 밖에 있다. 코어가 문장을 읽지 않으므로 `core/observation.py`가 04 §2.2·§4·§5의 규칙을 코드로 적용한다. 행이 하는 일은 여전히 전이표가 정한다. 이 해석은 모두 `spec_gaps.py`의 G51~G55에 적었고, 설계 담당이 구조화 필드로 옮기면 이 모듈을 그 필드를 읽도록 바꾼다.

## 현재 결과

- 필수 시험 ID 33개 전부와 M1~M44(M10a·M10b·M18a·M18b 포함)를 실행한다. 검사 수·실패 수는 `reports/dry_run.log`의 요약을 본다.
- G29~G50: 코어가 새 필드를 읽는다(`spec_gaps.py`의 `core_reads`). G47만 일부다. 기본값이 든 `envelopes.instruction.limits`를 `core_contract.reads`에 넣는 일은 `daemon_rules.json` 변경이라 이 과제의 허용 경로 밖이다. 코어는 과제 정의의 limits를 쓴다.
- 문장에서 꺼낸 토큰은 0종이다(`Rules.token_log`).
- 명세 공백 G51~G57 중 G54는 범위·본문 검사와 실패 처리를 구조화 술어로 연결해 일부 해소했다. 경로 패턴의 해석은 `gate_evaluator`에 명시돼 있다. 전이표는 사건 52개와 전이 행 94개를 갖는다. G56의 `result_wip_preserved`는 현재 임대의 보고가 `building`의 담당자 중단 기한 또는 인계 `stop` 단계의 `request_stop` 기한 전에 도착하고 검증을 통과하면 `wip_preserved_reported`와 수신 키·사용량을 기록한다.
- 범위 밖 WIP 보고는 같은 수신 조건을 기록 없이 검사한다. 조건을 충족하면 `building`과 `handoff` 모두 `result_out_of_scope`로 `returned`가 되며 반환값·저장 상태·저널은 R-01이다. 인계 중에는 임대를 끝내고 보존 자격까지 회수하며 작업 트리를 읽기 전용으로 바꾼다. 수신 창 밖의 WIP는 진단만 남긴다. 인계 중 다른 결과의 범위 위반은 기존 전이표 밖 조건(R-03)으로 반송한다. 어느 쪽도 수신 키와 사용량을 쓰지 않는다.
- 담당자 중단의 최초 기한은 현재 시도의 `owner_stop` 전이와 그에 따른 `request_stop` 저널 기록에서 읽는다. 예전 저장본의 인계 중단 시각만으로는 담당자 중단이 성립하지 않는다. 담당자 중단이 진행 중이면 전환 신호와 시험 실패 결과는 러너·Git 조회 없이 수신만 기록하고, 공통 임대 가드가 새 임대를 막는다. 발급 준비 도중 중단 기한에 이르면 결과를 처리할 트랜잭션에서 기한을 다시 확인한다. 중단 후 인계가 진행된 이전 저장본에도 최초 기한에 R-07을 적용한다.
- 모든 결과는 검사 전과 범위·본문 검사 뒤에 담당자 중단 기한을 확인한다. 검사 중 기한에 도달해도 해당 수신 트랜잭션에서 R-07로 임대를 종료한다. 처음 보는 유효 형식의 봉투는 R-11로 거부한다. 이후 전이표 밖의 CI 관측에도 R-07을 유지한다. 재시작은 기한을 검사한 뒤 재발송과 인계 재개를 결정한다. 기한 전에 재개된 인계도 보존 자격 발급 전, 작업 트리 스캔 뒤 커밋 전, 푸시 전에 기한을 다시 검사한다.
- 인계 보존 자격은 과제별 잠금을 잡고 저장소 트랜잭션 밖에서 발급한다. 발급 응답을 잃은 경우에도 발급을 시도한 임대 ID로 자격을 회수한다. 스캔 중 임대나 인계 단계가 바뀌면 이전 인계의 커밋과 푸시를 중단한다.
- 실행기 `init-task`는 등록과 선행 과제·시작 관문 평가를 한 트랜잭션에서 처리한다. 같은 ID로 동시에 초기화하면 한 건만 성공한다. 이미 등록된 ID는 `PreconditionFailed`로 거부하며 세대, 임대, 저널, 수신 키와 발송 대기 중인 지시까지 그대로 둔다. 재시작은 이전 저장본에 남은 `blocked` 과제의 선행 과제와 시작 관문도 재평가한다. [Audit 9 검증](../evidence/audit9-daemon-event-without-row/README.md).

## 정적 검사 실행과 범위

`python3 -I tools/daemon/static_checks.py`는 13개 정적 검사를 실제로 실행하고 각 결과와 위반 위치를 출력한다. 기본 규칙·모의 과제 경로는 스크립트 위치를 기준으로 정하므로 다른 작업 디렉터리에서도 실행할 수 있다. `--rules <경로>`·`--tasks <경로>`로 입력을 바꾼다. 종료 코드는 모두 통과하면 0, 위반이면 1, 입력 읽기·JSON·소스 구문 등 검사 완료 오류면 2다.

네트워크·동적 코드 검사는 AST 기반 허용 목록을 적용한다. `ALLOWED_IMPORTS`는 외부 모듈·하위 모듈과 사용할 멤버를 명시하고, `ALLOWED_LOCAL_MODULES`는 검사 대상 데몬 패키지의 모듈을 명시한다. 새 모듈·멤버와 와일드카드 가져오기는 기본 거부한다. `import`·`from ... import`의 별칭, 단순 변수 대입으로 전달된 모듈 별칭, 모듈 대상 `getattr`에도 같은 멤버 목록을 적용한다. 모듈의 계산된 속성명 조회는 거부하며, 일반 데이터·포트 객체의 `getattr`와 `re.compile`은 허용한다. 별칭은 범위·재대입에 걸쳐 보수적으로 누적하므로 허용된 코드도 검토가 필요할 수 있다.

추가 동적 코드 검사는 `__builtins__` 접근과 금지 멤버의 리터럴 `getattr` 조회, `os.exec*`·`os.spawn*`·`posix_spawn*` 등의 참조를 거부한다. 루프 검사는 AST 리터럴 조건이 참인 `while True:`·`while 1:` 등을 거부하며 주석·문자열 속 루프 예시는 실행문으로 보지 않는다. 기존 스케줄러 패턴 검사도 유지한다.

패턴 검사의 자체 제외는 이 검사기의 정확한 경로에만 적용한다. 하위 디렉터리를 포함해 다른 `static_checks.py`는 검사한다. `runner_verify/`의 기존 별도 검사 경계는 유지한다. 이 검사는 Python 샌드박스가 아니며, 일반 객체의 계산된 속성명·컨테이너/함수 반환을 통한 변수 흐름·입력에 의존하는 무한 루프까지 증명하지 않는다. [Audit 3 수정 증거](../evidence/audit3-daemon-static-check-bypasses/README.md)와 [Audit 4 허용 목록·회귀 증거](../evidence/audit4-daemon-static-check-bypass/README.md)를 참조한다.

## 증거 기록(reports/)

`reports/dry_run.log`(보고서), `reports/unittest.log`(시험 실행), [설계 묶음 요약](../../docs/blueprint/proposals/설계검토_결과/검증/실행로그_dry_run.txt)은 출처 두 줄을 공유한다. 로그를 커밋 전에 생성하므로 첫 줄에 `# generated from parent commit <sha> + tree hash of tools/daemon sources sha256:<hash>`로 바로 앞 부모와 변경을 반영한 소스의 내용 해시를 적는다. 둘째 줄 `# merge input main commit <sha>`는 병합에 사용한 main을 가리킨다. 병합 커밋에서는 둘째 부모이며, PR #797처럼 병합이 끝난 뒤 단일 부모로 수정하는 경우에는 부모에 이미 병합된 main을 그대로 기록한다.

해시는 `tools/daemon/`(`reports/`·`runner_verify/`·`__pycache__` 제외)·정본 데몬 규칙과 `tools/tests/test_daemon_dry_run.py`의 파일 내용으로 만든다. 저장소 루트에서 다시 계산한다.

```sh
{ find tools/daemon -path tools/daemon/reports -prune -o -path tools/daemon/runner_verify -prune -o -path '*/__pycache__' -prune -o -type f -print; \
  printf '%s\n' tools/tests/test_daemon_dry_run.py docs/blueprint/proposals/설계검토_결과/daemon_rules.json; \
} | LC_ALL=C sort | xargs sha256sum | sha256sum
```

`Cli.test_evidence_logs_name_the_parent_commit_and_source_hash`가 보고서와 시험 로그의 해시를 현재 소스와 대조한다. `Cli.test_dry_run_summary_and_reports_share_provenance`가 요약까지 세 파일의 출처를 대조한다. 소스를 고치면 세 로그를 함께 다시 만든다.

`Cli.test_evidence_logs_name_the_parent_commit_and_source_hash`는 두 로그의 해시를 다시 계산하고, `--scenario all --require-all`을 새로 실행한 전체 출력을 `dry_run.log` 본문과 비교한다. 별도 Python 프로세스에서 실행한 모의 코어 시험의 이름·결과·집계·종료 문구는 `unittest.log` 본문과 비교한다. 비교에서는 경과 시간만 치환한다.

소스가 바뀌면 위 해시로 두 머리말을 갱신하고, 전체 모의 실행과 `python3 -m tools.tests.test_daemon_dry_run --capture-unittest`의 결합 출력으로 각 본문을 수집한다. 이 수집 모드는 재귀 실행을 피하기 위해 `unittest.log` 본문을 재수집하는 시험 하나를 제외한다. 수집이 끝나면 `python3 -m unittest tools.tests.test_daemon_dry_run -v`로 전체 모음을 확인한다.

## 이 모의 검증이 증명하지 않는 것

실제 프로세스·파일 시스템(잠금·rename·fsync)·Git·원격 푸시·네트워크·CLI·모델 호출, 다중 프로세스 경쟁(스레드와 잠금으로만 시험), 실제 제공자 청구와 사용량 기록의 대조. 모의 Git의 트리 해시와 PR diff 레지스트리는 모델이다. 실제 diff 계산은 T-OP-09(실제 실행기)에서 실제 Git으로 확인한다(R8).
