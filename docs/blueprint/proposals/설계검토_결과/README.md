# 설계 검토 결과 묶음 (검토용, 수정판)

## 인계 기준: 제품 목적 (사용자 진행 지시 2026-10-13, 최상위 기준)

- 만드는 것은 **세 부분이 끝까지 연결된 완성품**이다: **철저한 데이터 수집·관리·레이블링 → 수준 높은 디지털 트윈 → 소비자가 쉽게 이해하는 직관적 UX/UI.** 목적은 보험 소비자와 공급자 사이의 **정보비대칭을 줄이는 것**이다. 소비자가 설계사의 설명을 검증하고, 불필요하거나 불리한 선택을 스스로 구별할 수 있어야 한다.
- 이 목적은 소개 문장이 아니라 실제 작업과 완료 기준에 연결된다: **[09_제품목적_대응표.md](09_제품목적_대응표.md)**(제품 목적 → 소비자 기능 → 데이터·레이블 → 트윈 → 화면 → 구현 작업 → 완료 증거, P01~P20)와 tasks.json의 done_criteria·required_test_ids. 미확보 사유 기록은 확보 완료가 아니다. 결과를 바꾸는 조건은 숨기지 않는다. 종합점수로 정답을 대신 정하지 않는다.
- **일부 상품 시연이나 자동 개발 데몬 완성을 첫 출시 완성품으로 바꾸지 않는다.** 데몬 과제(T-OP-00·T-OP-09, daemon_rules.json)는 개발 도구이며 출시 완성품의 일부가 아니다. 최종 관문 T-OP-08은 09의 모든 행(근거 있는 축소·후속 제외)이 등록부 증거로 닫혀야 통과한다(`purpose-rows-all-closed`).
- 범위를 줄이거나 후속으로 옮긴 것은 09의 "축소·후속" 칸에 근거(사용자 결정 ID·정본)와 함께만 적는다. 근거 없는 축소는 없다.

작성 2026-10-12 | 검토 대상 SHA **ffbcaf6**(사용자 검토 "수정 후 재검토", 상세 검토서 `검증/사용자검토_ffbcaf6/REVIEW.md`) → 2cdd663(수정판 1차) → 9554c96(수정판 2차, 독립 재검토 "수정 후 재검토", `검증/사용자재검토_9554c96/REVIEW.md`) → e02755a(수정판 3차, 재검토 S01~S03) → 10f470c(수정판 4차, 재검토 T01~T04) → 12c1726(수정판 5차, 재검토 U01·U02) → 1f70cdc(수정판 6차, U01·U02 대조) → 4411729(수정판 7차, U-05·G01~G28 반영 시작) | 상태: **수정판 7차 제출. 과제 실행·완료 기준으로 채택(사용자 결정 2026-10-13, [DEC-BUNDLE-STATUS](../../../decisions/DEC-BUNDLE-STATUS.md)): 09·tasks.json·daemon_rules.json이 과제 실행과 완료 판정의 기준이고 상위 계약 아래 09가 최상위 완료 기준이다. 09·tasks.json은 BLUEPRINT 하위 계약으로 한정 채택(ADR-0019). 09는 제품 완료 증거 기준, tasks.json은 데몬 작업 소스·개별 수락 기준이다. 상위 계약을 우선한다. 묶음의 나머지(01~08, 온톨로지 제안, U-01~U-04, A-01)와 common_done_criteria, daemon_rules.json은 이번 정본 채택 대상이 아니다. 나머지 정본 반영은 D-21 경로(새 ADR)와 PR별 작성 계열 밖 독립 리뷰를 따른다([ADR-0019](../../../decisions/ADR-0019-제품-완료와-작업-계약-한정-채택.md)).** 작성 세션은 실행하지 않았다.

## 0. 작성 주체와 실행 경로

- 작성: 사용자가 2026-10-12에 지정한 **설계 담당(아키텍트·감리) 역할 Fable**로 호출된 하위 에이전트. 실행 경로는 이 클라우드 세션의 claude CLI(2.1.296) 하위 에이전트. **자기 보고 모델명은 증명이 아니다.**
- 독립 리뷰·감리 없음. 커밋 고정과 독립 재검토 제출은 구현자가 한다. 작성 계열(claude) 밖 리뷰어는 현재 확인된 경로가 없다. 그것은 **이 묶음의 정본 반영 병합만** 막고, 사용자 검토와 다음 설계 작업은 막지 않는다.
- 금지 사항 준수: 정본·토의 자료·`검증/spec_check.py`·`검증/재현_ffbcaf6.txt`·`온톨로지/**`·`.github/workflows/**`를 고치지 않았다. 이 폴더의 README, 01~09, tasks.json, daemon_rules.json만 고쳤다. 커밋·푸시·CLI 설치·외부 수집·배포·가동·발송 없음. 비밀값·모델 식별자 원문·원문 발췌 없음. 생성기 중간 산출물은 저장소에 두지 않았다(세션 스크래치패드).

## 0.1 PR 완료 기준의 적용 상태

`tasks.json`은 과제 실행·완료 기준으로 채택됐지만([DEC-BUNDLE-STATUS](../../../decisions/DEC-BUNDLE-STATUS.md)), 그 안의 `common_done_criteria`는 PR 템플릿 채택과 별개이며 **채택 전 모든 PR에 구속력을 갖지 않는다**(`_common_done_criteria_status=non_binding_until_adopted`). 현행 PR 기준은 [BLUEPRINT](../../../BLUEPRINT.md)와 [PR 템플릿](../../../../.github/pull_request_template.md)이다. 채택 시 과제 ID, 작성 모델 역할·실행 경로, 대상 SHA, 테스트 로그 필드를 PR 템플릿에 반영하고 JSON의 적용 상태와 이 절·[03 §2](03_작업명세.md#2-모든-과제에-공통인-완료-기준)를 함께 갱신한다.

Audit 4(2026-11-04)의 추적 요구는 PR 본문의 `tasks.json` 과제 ID·노드 ID·09 P행을 `tools/ci/check_pr_body_traceability.py`로 확인하는 방식으로 적용했다. PR 템플릿은 이 노드의 허용 경로 밖이라 변경하지 않았고, 이는 `common_done_criteria` 전체의 채택이 아니며 위 적용 상태를 바꾸지 않는다. 이 선언은 공통 PR 기준의 적용 상태를 명확히 한다. 사용자 지시와 개별 과제에서 요구한 시험·로그 의무는 그대로 따른다. 제품 완료 판정은 계속 [09_제품목적_대응표](09_제품목적_대응표.md)의 완료 증거를 따른다. 검토용 완료 기준은 삭제하지 않는다.

## 1. 수정 이력 (ffbcaf6 대비)

| 판 | 내용 |
|---|---|
| ffbcaf6 | 첫 제출(01~06, tasks.json, daemon_rules.json). 검토 대상 4549fd0 |
| 수정판 1차(2cdd663) | 사용자 검토 요지(상세 검토서 수신 전) 반영. 유지한 것: 구역 분리, 개인 영역 보호, 온톨로지와 계산 엔진의 역할 구분, 근거·정정 이력, 독립 리뷰 방향 |
| 수정판 2차(9554c96) | 상세 검토서 원본 F01~F12 대조. tasks.json 0.3(decision_gates 네 키, path_policy·Cargo 잠금, feature_registry 증거·수락 시험, test_profiles, verification_kind, 필수 시험 ID 36종), daemon_rules 0.3(noop 사건, 모든 활성 상태의 head_sha_changed, merged_invalid_approval, hard_stop, budget_enforcement, signal_validation, execution_core, record_separation), 02 §6a 근거 정책·비교 자격·environment 분리, 08_요구추적표 신설, WP 개수 정정(실제 WP 행 40개). 상세는 [07_수정대응표.md](07_수정대응표.md) |
| 수정판 3차(e02755a) | 독립 재검토 9554c96의 R01~R06 대조(07 §1a). R01 판의 구성과 근거 묶음·판정 결과 셋(02 §1.1·§1.2·§1.3a, T-KN-01 시험 4종), R02 입력 단계 연결 검증(02 §1.7·C-26, 01 §4, T-TW-01 시험 4종), R03 검사 도구와 통합 시험 분리(T-CT-06/T-CT-07 신설, T-KN-03, T-KN-01→T-KN-04 프로필 시험), R04 데몬 전이·늦은 결과 no-op·인계 순서·공통 임대 가드·병합 관측 필드(daemon_rules 0.3: handoff_sequence, lease_guards, late_envelope_rejected, merge_observation_fields; T-OP-00 시험 5종), R05 봉투 권한 필드 real_data_allowed·canon_change_approval(R-13, T-CT-02), R06 가격 원시 보존·조항 ID 한 형식·이유 종류별 근거(02 §1.1·§1.5·§6, T-KN-04·T-DT-02·T-AP-09). 릴리스 input_stage_edition(02 §1.3). A-01 권고 문구 기록(02 §1.6, 07 §3). 온톨로지 쪽 수정(K16·K13·resolve, rel:case-r26, 결과 21/21)은 구현자가 했다 |
| 수정판 4차(10f470c) | 재검토 e02755a의 S02·S03만 좁혀 반영(07 §1b). S02 인계 순서를 stop → isolate → confirm_quiescent → preserve(데몬 보존 전용 자격) → revoke_token → issue_next_lease로 개정하고 정지 확인 조건(`concurrency.quiescence`)을 둠. S03 `lease_generation` 기반 멱등 키와 `duplicate_delivery`/`retry` 정책 분리, 임대 발급 전이의 side_effects. T-OP-00·T-OP-09에 handoff-quiescent-before-preserve·duplicate-delivery-noop·retry-new-idempotency-key(M33~M35, R11~R13). **명세 수정이며 실제 데몬 동작 증명이 아니다.** S01(복수 특약 후보 복수 차단)은 구현자가 온톨로지를 고친 뒤 02 §1.7·T-TW-01 문구를 맞춘다(4차 미반영). 검사기 G34 순서 변경·G42 추가는 구현자 몫이었다. 갱신 전 검사기를 4차 계약에 실행하면 옛 G34는 실패한다 |
| 수정판 5차(12c1726) | 재검토 10f470c의 T01~T04만 좁혀 반영(07 §1c). T01(구현자 온톨로지 수정: 범위 미확인 연결 scope_unknown 보류·무관한 특약 허용·경쟁 판 보류·순서 독립, 결과 24/24)을 02 §1.7·T-TW-01에 반영. T02 `preserve_manifest`(git write-tree tree OID 비교, 삭제·미추적·모드·링크·제외 경로 정의, 정지 확인과 보존 확인이 같은 함수). T03 `handoff_blocked` 상태·실패 사건 전이·`handoff_failure_policy`(always_revoke에 preserve_credential, max_attempts, recovery_decision, R-14), 로컬/원격 보존 상태 분리. T04 `envelope_identity=envelope_id`·멱등 키에 envelope_id, `lease_issue`(issue_lease 단일 발급, atomic_record, restart_recovery), 전이·인계 단계의 별도 증가 제거. T-OP-00·T-OP-09에 5종 시험(M36~M40, R14~R18). **T02~T04는 명세 수정이며 실제 데몬 동작 증명이 아니다** |
| 수정판 6차(1f70cdc) | 재검토 12c1726의 U01·U02만 반영(07 §1d). U01: 02 §1.2 `applies_to`·`application_scope_complete`, §1.7 1a 재작성(정의 위치≠적용 관계, 건너뛰기는 (가)(나) 둘 다, 사례 시험 전제), T-TW-01 시험 2종(온톨로지 쪽은 구현자 진행 중). U02: 복구 실패 뒤 재발급 규칙 통일(returned(R-08) → owner_resolved → queued → issue_lease, 자동 재발급 없음), `state_integrity`(정상 만료 vs 손상, 재발송 조건), 봉투에 lease_generation·lease_expires_at, 수신 측 검증, **모의 코어 계약 `core_contract`와 `transitions[].cond` 구조화**(05 §5a), T-OP-00 M41~M44·T-OP-09 R19~R22. **계약 정리이며 동작 증명이 아니다. 모의 코어 구현·실행은 빌더가 한다** |
| 수정판 7차(4411729) | **[사용자 결정 U-05, 2026-10-13] 개발 비용 정책** 반영: daemon_rules `budget_enforcement` → `usage_recording`(기록만, 상한 없음, 기록 실패가 실행을 막지 않음), 봉투 `budget` → `limits`(max_wall_s는 응답 없음·무한 반복 통제), budget_exhausted 사건·예산 소진 정지 삭제, R-07을 max_wall_s 초과로 재정의, lease_guards의 예약을 `usage_slot_ready`로, hard_stop은 중단 지시·응답 없음·비밀값용으로만. T-OP-00·T-OP-09 `usage-recorded-not-capped`. 남은 사용자 결정에서 비용 상한 삭제(README §5, 04 §9, 05 §3, 07 §5). **빌더 발견 명세 공백 G01~G28 구조화**(07 §1e): 수치 필드 숫자화(+decided), side_effects {id,args}, return_code, retry_limits·attempt_counting, state_corrupted 전이, noop_rules, event_catalog, envelopes.signal/heartbeat/fence_violation_report, secret_patterns, fenced_write, 검사 순서 등. 명세 수정이며 동작 증명 아님. 빌더가 바뀐 계약으로 모의 코어를 고쳐 재실행한다 |

읽은 자료는 이전 판과 같고, 추가로 `공개지식_모델_토의초안.md` §1, `공개지식_모델_1차_정리.md` §3, `불확실_상황_시험.md` §2, `소비자_기능_필요정보.md` §4·§6, 온톨로지 onto-0.2(tbox·abox·ontology_check.py·결과.txt), `검증/spec_check.py`·`재현_ffbcaf6.txt`를 읽었다. 사용자 상세 검토서(REVIEW.md, check_results.json)는 읽지 못했다.

## 2. 검증 실행 기록

| 검증 | 결과 | 종류 |
|---|---|---|
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 현행 검사기 실행 결과를 보존한 로그 **기계 검사 49/49 · 존재 검사 92/92 · 전체 통과**. G12·G12c(09 §6 시험 ID), G12d(과제별 필수 ID 실행 계약), G17(비-Cargo manifest·lockfile), G20(증거 내용) 강화 뒤의 실행이다. [보존 로그](검증/실행로그_spec_check.txt) | JSON 구조·그래프 정합성 및 필드·문구 존재 검사 |
| `python3 -I docs/blueprint/proposals/온톨로지/검증/ontology_check.py <runner>` (onto-0.2, 기준 릴리스 rel:case-r26, D4·D5·D8·D9·E1~E4·P1·S01·S01b·T01 회귀 포함) | 구현자 실행 기록(`검증/결과.txt`, 이 세션 재실행 아님). **"r24 K1 위반 재현 True · r25·r26 위반 0 True · 범위 관계 narrower True · 질문 11/11 · 제약 자체 시험 15/15 · 릴리스·문서 모델 시험 25/25 · 전체 통과"**(T01 뒤 구현자 재실행; 3차 21/21, 4차 23/23). 출력이 `검증/결과.txt`와 동일 | 동작 검증(토의 자료·시험 전용 검증기, historical_fixture 프로필). 약관 해석 정확도·서비스 코드는 검증하지 않음 |
| `cargo test --all`, `vocab_check.py`, `validation_check.py` (ffbcaf6 시점) | 전부 통과 | 기존 엔진·어휘·검증 자료 검사. 이 묶음의 설계와 무관 |
| tasks.json, daemon_rules.json | JSON 적재 성공(생성기 검증), 문서 인용 과제 ID 전부 존재 | 구조 |

이전 명세 검사기와 데몬 모의 실행의 재실행 결과는 [Audit 8 검증 기록](../../../../tools/evidence/audit8-design-readme-counters/README.md)과 [Audit 9 검사기 사각지대 기록](../../../../tools/evidence/audit9-spec-check-blind-spots/README.md)에 있다. Audit 9에서 G12·G12c(09 §6 ID), G17(비-Cargo manifest·lockfile), G20(증거 내용)을 강화했고, 이후 G12d를 추가해 위 명세 검사 결과를 갱신했다.

**CI design-specs 작업(구현자 추가)이 검사하지 않는 것:** 제품 의미의 적절성, 약관 해석 정확도, 설계 문서의 정본 적합성, 이 묶음이 설명하는 서비스 코드(아직 없음), 실제 데몬·CLI의 동작.

## 3. 결과물

| 파일 | 내용 |
|---|---|
| [01_코드설계.md](01_코드설계.md) | 구역 책임(영역 C 판단 기준 관리 추가)·허용 의존, 기능 모듈 배정, 질문→조회→입력 단계→엔진→설명→의존 기록→필요성 판단 흐름, 재사용 범위표, 트윈 모듈, §7a 수정판 흐름 규칙 |
| [02_구현계약.md](02_구현계약.md) | 데이터(원본·구획·본문 판·계열, 주장 통합, 릴리스 고정·사용 제한 공지, 개인 객체, **§1.5 판단 기준·적용 승인 관문, §1.6 결론별 의존·부분 보류**), API, 이벤트, 오류, 버전, 근거 문법·사슬, 개인정보 경계, 시험 전용 유지·승격 경로, C-01~C-28, **§10 구현됨/설계 구분** |
| [03_작업명세.md](03_작업명세.md) + [tasks.json](tasks.json) | 과제 70개(T-CT-07 신설, Audit 1에서 T-CT-08 추가, Audit 8에서 T-CT-09·T-CT-10 추가 및 S1 모의 경로 T-OP-10 분리, Audit 9에서 실제 빌드 산출물을 배포하는 리허설 환경 T-OP-11과 두 경로 AI 분모 조사 T-DT-07 추가, 교보라이프플래닛 오프라인 파일럿 T-DT-08 추가)(schema 0.3: produces/consumes, decision_gates 네 키, path_policy, final_gate, feature_registry 64(증거·수락 시험), test_profiles, required_test_ids, verification_kind) |
| [04_자동개발명세.md](04_자동개발명세.md) + [daemon_rules.json](daemon_rules.json) | 상태 기계·사건, 결정 관문, 병합 뒤 상태, 출처 제한 전환 신호, 펜싱 토큰·격리·자격 회수(**명세됨/모의 검증 대상/실제 실행기 검증 필요** 표기), safety_verification_status |
| [05_VM실행준비.md](05_VM실행준비.md) | CLI 확인 절차, §1b 종료 코드 확인표(전부 미확인), "확인됨" 기준, 한도, 비밀값, 모의 검증 M1~M44(T-OP-00)와 §5a 모의 코어 인터페이스, 실제 실행기 검증 R1~R22(T-OP-09) |
| [06_검토사항_점검.md](06_검토사항_점검.md) | 검토 요청 1~8 판정, 선택안(D-05·D-09(onto-0.2 반영)·D-10·D-15·D-02 일부), 온톨로지 보강, 정본 충돌 점검 |
| [07_수정대응표.md](07_수정대응표.md) | 원본 F01~F12(R 번호 병기) + §1a 재검토 R01~R06(R02 추가 결함 행 포함) + 본문 항목 + A-01~A-04. 지적마다 변경 위치·검증 증거(시험 종류)·증명 범위·미검증·검토 후 발견 사례 |
| [09_제품목적_대응표.md](09_제품목적_대응표.md) | 인계 최상위 기준. 제품 목적 → 소비자 기능 → 데이터·레이블 → 트윈 → 화면 → 구현 작업 → 완료 증거(P01~P20, 다섯 영역), 축소·후속 칸(근거 있는 것만), 완성품이 아닌 것(데몬·시연·스켈레톤), 최종 관문 연결. 08과 상호 참조 |
| [08_요구추적표.md](08_요구추적표.md) | 요구(R01~R26, 토의 추가 요구, Q1~Q7) → 계약 → 작업 → 실제 데이터/화면 시험 → 출시 증거. 출시 증거는 전부 아직 없음 |

## 4. 핵심 판단 요약 — [설계 담당 결정(감리 대상)]

1. 구역은 정본 BP-D-15 다섯 개 그대로. knowledge 안에 **책임 영역 C(판단 기준 관리)**를 모듈로 둔다([사용자 결정 2026-10-12]). 설계 승인은 특정 기준의 서비스 적용 승인이 아니며, 적용은 별도 관문(criteria_application, D-08)으로만.
2. Assertion과 FieldAssertion 통합 저장. 문서는 원본(관측) → 구획(판단, 지문) → 본문 판(판단, ReviewDecision으로만 accepted) → 계열. 본문 같아도 참조 별표·정의·범위가 다르면 다른 판(K16).
3. 릴리스는 구성원 목록(주장·노드·조항·구획·판·공백·가격·기준 릴리스 참조) + 규칙 파일 해시 + 내용 해시로 고정(K15). 재현(view)과 사용 제한(ReleaseNotice, 영향 담보 단위)은 다른 장치.
4. 결론별 의존 기록. 미확인과 겹치는 결론만 보류, 독립 계약 결과 유지, 합산은 포함하지 못한 계약을 밝힘(토의 9차).
5. 온톨로지 사례는 시험 전용 고정(origin=fixture, decision.by=fixture_assumption, fixture_only). 지름길은 B1~B9에서 막힘(설계).
6. 트윈 축을 S0~S1에 고정. 범위 관계는 공식 CodeSystem 있을 때만 accepted.
7. 데몬은 전령. 전이표 밖 조건은 반송. 시작 전이는 decision_gates.start만, 병합 대기는 merge만. 선행 충족은 post_merge_states. 전환 신호는 모델 제공자 응답·실행기 종료 코드·프로브만.
8. 늦은 쓰기 차단의 모의 코어(T-OP-00)와 실제 실행기 검증 도구(T-OP-09)는 **구현됨**이며 서로 분리된 개발 도구다(§7). 두 과제 모두 병합됐으며(#21·#97, #98) 명세 공백 G47 일부·G51~G57은 남은 후속이다. [2026-10-16 실행 보고서](../../../vm_check/2026-10-16/RESULTS.md)는 R1~R22 중 PASS 17·PARTIAL 5·FAIL 0이다. R6·R7의 claude 외 CLI와 R9·R11·R21의 벤더 CLI 동작은 미확인이다. 로컬 시험 원격·대역 스크립트로 확인한 범위를 실제 호스트의 늦은 쓰기 차단 전체나 가동 승인으로 확대하지 않는다.
9. 수치(임대 TTL·동시 임대·grace_s·window_s·max_attempts)는 정하지 않았다(JSON에는 보수 기본값 숫자 + `decided: false`). 비용 상한은 사용자 결정 U-05(2026-10-13)로 두지 않는다.

## 5. [사용자 결정 필요]로 올린 항목

| 항목 | 위치 | 권고 |
|---|---|---|
| 모델 계열 해석 | 04 §10 | 설정안 §3.3 해석 채택(더 엄격) |
| 데몬 수치(임대 TTL, 동시 임대, grace_s, quiescence window_s, 인계 실패 max_attempts, max_wall_s) — 비용 상한은 U-05로 목록에서 삭제 | 04 §8·§9·§10, 05 §3 | 보수 기본값(숫자, decided:false)으로 모의 작업 뒤 조정 |
| D-08: 판단 기준 서비스 적용 관문(적용 기준·기본 필요액 제공 여부·산출 근거) | 02 §1.5, T-KN-14(release 관문) | 범위를 관문으로 좁혔다. 결정은 대기 |
| A-01: 정본 SYSTEM_CONTRACT의 '개인 계산 일괄 보류' 문구 | 07 §3, 02 §1.6 | 재검토 권고안 그대로 기록: "불확실성이 영향을 줄 수 있는 결론만 보류한다. 영향 범위를 모르면 잠재적으로 영향받는 결론을 넓게 보류한다." '그 계약만 보류'로 좁히지 않는다. 결정은 사용자 몫이며 이 수정을 막지 않는다. D-21 경로. 그 전까지 02 §1.6을 따르되 정본과 다르다고 표시 |
| U-01~U-04·온톨로지 객체(onto-0.2)·판단 기준 영역의 정본 반영 | 06 §4.3 O-10, §5 | D-21 경로(새 ADR). 정본은 고치지 않았다 |
| ADR-0003 상태 정리 | 06 §5 | 통합안 §5 그대로 |
| 기존 D-02·D-03·D-06·D-07·D-11·D-12·D-13·D-14·D-16·D-17·D-18·D-20 | 통합안 §8.4 | 변경 없음 |

## 6. 차단 범위표 (tasks.json `decision_gates` 네 키에서 생성. 시작 조건으로 묶지 않는다)

작업 묶음의 `D-xx`와 Blueprint 확정 방향 `BP-D-xx`는 번호가 같아도 별개다. 02~18번의 주제와 근거는 구분표에서 확인한다. [결정 원장 §1.2의 ID 구분표](../../DECISIONS.md#decision-id-namespaces).

[결정 원장 §3.1](../../DECISIONS.md#31-결정-게이트-기록-dec-)의 상태·결정자·원문과 `tasks.json`의 네 작업 관문을 이 표에 반영한다. 단계 열은 적용 대상 과제이며 실데이터 접근·등록·병합·출시 판정과 별개다. 좁은 적용 범위와 잔여 조건은 결정 원문과 원장을 따른다.

원장이나 작업 관문을 변경한 뒤 저장소 루트에서 `python3 -I tools/decision_status.py --write`로 색인·표를 갱신한다. `python3 -I tools/decision_status.py`로 정합성을 검사한다.

<!-- decision-status-table:start -->
| 결정·기록 | 상태 | 결정자 | 시작(start) | 실데이터(real_data) | 병합(merge) | 출시·서비스 적용(release) |
| --- | --- | --- | --- | --- | --- | --- |
| [BUNDLE-STATUS](../../../decisions/DEC-BUNDLE-STATUS.md) | 부분 대체 | 사용자(실행 기준)·어시스턴트(ONJEON, 정본 지위 구분) | — | — | — | — |
| [CANON-AUDIT7-CONTRACT-EFFECT](../../../decisions/DEC-CANON-AUDIT7-CONTRACT-EFFECT.md) | 위임 결정 | Codex | — | — | — | — |
| [CANON-T-CT-02](../../../decisions/DEC-CANON-T-CT-02.md) | 조건부 승인 | Fable 5.1 (ONJEON autoloop) | — | — | — | — |
| [D-02](../../../decisions/DEC-D-02.md) | 잠정 개발 기준 | Fable 5.1 (ONJEON autoloop) | T-OP-03 | T-KN-06, T-OP-02 | T-OP-02 | — |
| [D-03](../../../decisions/DEC-D-03.md) | 위임 결정 | 어시스턴트(ONJEON) | T-OP-11, T-OP-07 | — | — | — |
| [D-04](../../../decisions/DEC-D-04.md) | 기록 범위 해결 | 준태님(소유자) | — | — | — | — |
| [D-06](../../../decisions/DEC-D-06.md) | 위임 결정 | 어시스턴트(ONJEON) | — | — | T-AP-08 | — |
| [D-07](../../../decisions/DEC-D-07.md) | 잠정 개발 기준 | Fable 5.1 (ONJEON autoloop) | — | — | T-AP-08 | — |
| [D-08](../../../decisions/DEC-D-08.md) | 잠정 개발 기준 | Fable 5.1 (ONJEON autoloop), 2026-10-12 소유자 결정 범위 확인 | — | — | — | T-KN-14 |
| [D-09](../../../decisions/DEC-D-09.md) | 감리 대기·미승인 | — | — | — | T-CT-05 | — |
| [D-10](../../../decisions/DEC-D-10.md) | 감리 대기·미승인 | — | — | — | T-CT-05 | — |
| [D-12](../../../decisions/DEC-D-12.md) | 기록 범위 해결 | 준태님(소유자) | — | — | — | T-AP-02, T-OP-07 |
| [D-14](../../../decisions/DEC-D-14.md) | 위임 결정 | 어시스턴트(ONJEON) | — | — | T-KN-11 | — |
| [D-15](../../../decisions/DEC-D-15.md) | 감리 대기·미승인 | — | — | — | T-CT-03, T-CT-08, T-MB-01 | — |
| [D-16](../../../decisions/DEC-D-16.md) | 잠정 개발 기준 | Fable 5.1 (ONJEON autoloop) | T-UX-01 | — | — | — |
| [D-17](../../../decisions/DEC-D-17.md) | 위임 결정 | 어시스턴트(ONJEON) | — | T-PS-01, T-PS-02, T-PS-03 | — | T-OP-07 |
| [D-18](../../../decisions/DEC-D-18.md) | 위임 결정 | 어시스턴트(ONJEON) | — | — | — | T-OP-07 |
| [O02](../../../decisions/DEC-O02.md) | 위임 결정 | 어시스턴트(ONJEON) | — | T-DT-06 | — | — |
| [O03](../../../decisions/DEC-O03.md) | 범위만 기록·내용 미정 | — | — | — | — | T-KN-05, T-KN-08 |
| [O04](../../../decisions/DEC-O04.md) | 기록 범위 해결(잠정 기준) | Fable 5.1 (ONJEON autoloop) | — | — | — | T-KN-09 |
| [O12](../../../decisions/DEC-O12.md) | 기록 범위 해결(잠정 기준) | Fable 5.1 (ONJEON autoloop) | — | — | — | T-TW-04, T-TW-05 |
| [O14](../../../decisions/DEC-O14.md) | 위임 결정 | 어시스턴트(ONJEON) | — | — | T-OP-04 | — |
| [O16](../../../decisions/DEC-D-12.md) | 기록 범위 해결 | 준태님(소유자) | — | — | — | — |
| [O17](../../../decisions/DEC-O17.md) | 위임 결정 | 어시스턴트(ONJEON) | — | — | — | T-DT-05 |
| O19 | 미정 | — | — | T-DT-04, T-DT-07 | — | — |
<!-- decision-status-table:end -->

- D-12·O16에서 해결된 범위는 소비자 앱의 원문 표시다. 공개 저장소의 새 발췌 추가·재배포는 잔여 조건을 따른다.
- T-CT-05는 D-09와 D-10의 감리 통과 근거와 두 ID의 별도 등록을 병합 단계에서 요구한다. 선행 과제를 충족하면 작성·로컬 시험을 진행할 수 있다.
- O03의 release 관문은 정규 라벨 승격에 적용한다. 후보 추출·로컬 시험·병합은 가능하다.
- 독립 리뷰 경로 부재는 모든 PR 병합을 막는다. 작성·로컬 시험·설계·사용자 검토는 가능하다.
- 2026-10-13에 병합된 PR #3의 ADR-0018은 T-DT-04·T-TW-05의 입력이다.
- T-CT-02의 정본 변경은 사용자 지시와 ADR 절차 뒤 병합한다.

D-04 기록: [DEC-D-04](../../../decisions/DEC-D-04.md)와 [소유자 위험 수용](../../audits/2026-11-10_d04_token_risk_acceptance.md)에 따라 기존 R2 토큰은 폐기하지 않는다.
결정자: 준태님(소유자). 최초 결정: 2026-10-13 17:53 KST, 2026-11-02 확인, 2026-11-10 재확인.
재발급 없이 사용한다. D-04는 해결이며 폐기·재발급 차단과 추가 D-04 등록 요구를 제거했다. ONJEON box secrets env에서만 읽고 값 출력·로그 금지.
O14·O17·D-02·O19·ADR-0017과 다른 관문은 유지한다. 실제 R2 보존·S1·첫 출시 완료 증거를 대신하지 않는다.

## 7. 구현됨 / 설계 구분 (보고 정확성)

현재 전체 구현 현황은 [BLUEPRINT §11](../../../BLUEPRINT.md)을 따른다. 02 §10의 표는 이 묶음의 계약별 구분이며 전체 제품의 최신 구현 목록을 대신하지 않는다.

데몬 공용 모의 코어 T-OP-00(`tools/daemon/core/`, `tools/daemon/dry_run.py`)와 실제 실행기 검증 도구 T-OP-09(`tools/daemon/runner_verify/`)는 **구현됨**이다. [모의 필수 시험 ID 33개 전부 실행](../../../../tools/daemon/README.md) 여부는 `dry_run.py --scenario all --require-all`과 `tools/tests/test_daemon_dry_run.py`에서 대조한다. 실제 실행기의 결과·한계는 §4.8과 [인계 README §3](그록봇_인계/README.md#3-가동-전-단계-순서대로-각-단계는-앞-단계-통과가-조건)을 따른다. 이들은 개발 도구이며 상주 데몬·스케줄러 구현이나 가동 승인, 첫 출시 완료 증거가 아니다. 제품 완료 판정은 계속 09의 완료 증거를 따른다.

[Audit 5 설계 묶음 상태 동기화](../../audits/2026-11-10_design_bundle_status_stale.md)는 문서 정합성 기록이며 실제 데몬 가동·출시 완료 증거를 대신하지 않는다. 이 문서·02·05·06·인계 README의 상태·개수·검증 범위 정정과 회귀 시험은 [Audit 6 실행 증거](../../../../tools/evidence/audit6-spec-docs-stale-daemon-status/README.md)에 기록한다.

## 8. 이 묶음에 들어 있지 않은 것

자동 개발 가동, 자동 병합, 병합, 커밋·푸시, 배포, 외부 문의 발송, CLI 설치, 외부 사이트 수집, 정본·토의 자료·검증기·워크플로 변경, 규제 검토(해당 항목은 "규제 검토 대상, 이 문서는 판단하지 않음"), 보험 지식 검수, 현재 클라우드 환경의 데몬 생성, 수정 완료 판정.

## 9. 스스로 확인하지 못한 것

- VM의 CLI·인증·모델·한도·종료 코드(05 §1b 전부 미확인). GPT Astra·Grok·SWE2·GLM 경로.
- 사용자 상세 검토서 밖의 추가 요구(있다면). 검토서 F01~F12·본문·다음 작업 1~3은 07에 대응시켰다.
- 데몬 안전장치의 실제 호스트·벤더 CLI 전체 동작. T-OP-00·T-OP-09 도구와 실행 기록은 있으며(§4.8·§7), R6·R7·R9·R11·R21의 PARTIAL과 실제 호스트의 보호 브랜치·단기 자격 확인은 남아 있다.
- 과제 크기·순서·수치의 적정성. 크레이트·스크립트 이름의 최종 확정.
- 판단 기준·부분 보류·릴리스 공지의 제품 의미 적절성(사람 검토 대상).
- G10(CI 단계)은 구현자 커밋에 달려 있다.

## 10. 다음 검토자에게

구현자가 커밋을 고정하고 독립 재검토를 제출한다. 작성 계열(claude) 밖 리뷰어가 대상 SHA에 고정해 검토해야 하며 현재 확인된 경로가 없으므로 정본 반영 병합만 기다린다. "수정 완료"는 독립 재검토의 판정이다. 자동 개발 가동은 사용자가 2026-10-13에 결정했고(그록봇_인계/README.md), 이후 검토는 PR 단위로 한다. 이 묶음 자체는 가동 장치를 포함하지 않는다. 두 지위의 구분은 [DEC-BUNDLE-STATUS](../../../decisions/DEC-BUNDLE-STATUS.md)를 따른다.
