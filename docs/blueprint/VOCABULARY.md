# 상태 어휘 (생성 문서)

버전 1.12.0 | 2026-12-31 | 정본: `packages/schemas/vocabulary.json`

> 이 문서는 `python3 tools/vocab_check.py --write`로 생성한다. 직접 고치지 않는다.

## 규칙

- 축(axis)이 다른 상태를 한 값에 섞지 않는다. 값 상태·검수 상태·기능 자격·화면 상태·초안 상태는 서로 다른 축이다.
- 저장값은 소문자 snake_case ASCII다. 화면 문구는 이 파일의 screen_ko만 쓴다.
- deprecated_aliases는 과거 문서 표기다. 계약 문서와 코드에서 쓰지 않는다(tools/vocab_check.py가 검사).
- 알 수 없는 값은 성공으로 처리하지 않는다. 역직렬화 실패로 다룬다.
- 새 값은 이 파일에 먼저 추가하고 docs/blueprint/VOCABULARY.md를 다시 생성한다.

## 축 목록

전체 55개 축.

| 축 | 이름 | 적용 대상 | 계층 |
|---|---|---|---|
| `acquisition_status` | 수집 상태 | ExpectedDocument, ExpectedPrice, DiscoveryManifest 항목 | L0-L1 |
| `archive_reproduction` | 보관본 재현 결과 | 보존한 원본(raw 객체)과 그 파생물 | L1-L2 |
| `source_change` | 현재 출처 변경 감지 | 원 URL에서 지금 받은 문서 | L0-L1 |
| `entity_evidence` | 기관 존재 근거 | 수집 대상 목록의 보험사·공제 기관 행 | L0 |
| `host_access` | 호스트 접근 결과 | 출처·홈페이지·공시 페이지 요청 | L0-L1 |
| `pipeline_stage` | 처리 단계 | 보관된 문서와 그 파생물 | L1-L7 |
| `pipeline_block` | 처리 차단 | 처리 단계와 함께 기록 | L1-L7 |
| `value_state` | 필드 값 상태 | FieldAssertion, PremiumObservation의 각 값 | L3-L5 |
| `review_status` | 검수 상태 | FieldAssertion, PremiumObservation, Rule | L4 |
| `clause_path_basis` | 조항 경로 근거 | ClauseOccurrence.clause_path | L2 |
| `relation_type` | 관계 유형 | 담보·특약·외부 파라미터 사이의 관계 간선 | L4 |
| `amount_form` | 금액 표현 형식 | FieldAssertion(지급 금액) | L3-L4 |
| `hold_reason` | 보류 사유 | review_status=hold 또는 pipeline_block=hold | L2-L7 |
| `capability` | 기능 자격 | 담보 발생본(및 필드 묶음) | L5-L8 |
| `capability_state` | 기능 자격 상태 | (대상, capability) 쌍 | L5-L8 |
| `display_status` | 화면 데이터 상태 | 화면에 나가는 필드·문장·칸 | L8-L9 |
| `plan_action` | 초안 행동 | 보완안 초안의 담보 그룹 행(사용자가 정함) | L8-L9 |
| `row_label` | 행 라벨 | 내 설계 담보 행의 우측 라벨(파생) | L8-L9 |
| `tri` | 3값 | 규칙 엔진의 조건 | L6 |
| `payout` | 지급 판정 | EvaluationResult | L6-L8 |
| `contract_effect` | 계약 효과 | Rule.contract_effect, EvaluationResult.contract_effect의 effect·conditional_effect | L6-L8 |
| `contract_effect_kind` | 계약 효과 판정 | EvaluationResult.contract_effect.kind | L6-L8 |
| `amount_kind` | 금액 형태 | EvaluationResult의 금액 | L6-L8 |
| `calculation_issue_code` | 금액 계산 보류 사유 | EvaluationResult.amount_issues | L6-L9 |
| `price_basis` | 가격 근거 | PremiumObservation | L3-L9 |
| `derivation_kind` | 가격 파생 방식 | PremiumObservation, 가격 표시 | L3-L9 |
| `price_unavailable_reason` | 가격 미확인 사유 | 비교 기준 안에서 가격이 없을 때 | L5-L9 |
| `freshness` | 최신성 | 소스, 가격, 릴리스 | L0-L9 |
| `policy_holdings_status` | 가입내역 상태 | 프로필 | 개인 영역, L8 |
| `contract_version_match` | 계약 버전 매칭 | PersonalPolicy와 ProductVersion의 연결 | 개인 영역, L5 |
| `sensitivity` | 민감도 | 모든 데이터와 파생물 | 전 계층 |
| `criticality` | 중요도 | 필드·규칙 | L4 |
| `diff_group` | 차이 묶음 | 두 안 비교 | L8-L9 |
| `diff_type` | 차이 유형 | 두 안 비교의 항목 | L8-L9 |
| `doc_role` | 문서 역할 | RawAsset, ExpectedDocument | L0-L2 |
| `sale_status` | 판매 상태 | ProductVersion | L0, L5 |
| `publication_state` | 규칙 공개 상태 | Rule | L6-L7 |
| `evidence_role` | 근거 역할 | Assertion.evidence[] | L2 |
| `scope_relation` | 범위 관계 | DiseaseCategory 사이의 scope_relation 주장 | L2 |
| `correction_reason` | 정정 사유 | Assertion, CriterionVersion (supersedes가 있는 판) | L2 |
| `assertion_origin` | 주장 출처 구분 | Assertion, CriterionVersion | L2 |
| `fact_source` | 정보 출처 | 계약 구성 요소(components[]) 사실 | L3 |
| `fact_kind` | 실제·가정 구분 | 계약 구성 요소(components[]) 사실 | L3 |
| `confirm_party` | 확인 주체 | 계약 구성 요소(components[]) 사실 | L3 |
| `error_class` | 오류 클래스 | 오류 응답 {error_class, code, message_key, retryable, trace_id} | L4 |
| `usage_restriction` | 사용 제한 | result_state(뷰모델 공통 필드) | L4 |
| `knowledge_freshness` | 지식 최신성 | result_state(뷰모델 공통 필드) | L4 |
| `need_verdict` | 필요성 판단 결과 | need_result.verdict | L4 |
| `criterion_source_kind` | 기준 출처 종류 | criterion_version.sources[].evidence_kind | L2 |
| `input_type` | 규칙 입력 타입 | Rule.inputs (InputType) | L6 |
| `rounding` | 규칙 금액 반올림 | Rule DSL rounding parameters (Rounding) | L6 |
| `duration_unit` | 규칙 날짜 기간 단위 | Rule DSL date_add.unit (DurUnit) | L6 |
| `rule_operator` | 규칙 DSL 연산자 | Rule.eligibility, Rule.amount expression objects | L6 |
| `evidence_kind` | 근거 종류 | Amount, CompareCell | L8-L9 |
| `applicability` | 적용 여부 | Amount, CompareCell | L8-L9 |

## `acquisition_status` 수집 상태

분모의 한 항목을 확보했는가, 못 했다면 왜인가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `unqueried` | 아직 조회하지 않음 | 아직 확인하지 않았어요 | - |
| `blocked` | 소스가 접근을 막음(인증·차단·요청 제한). 우회하지 않음 | 접근이 막혀 있어요 | - |
| `failed` | 시도했으나 오류로 실패(재시도 상한 도달 포함) | 가져오지 못했어요 | - |
| `not_found` | 조회 증거가 있으나 해당 항목이 없음 | 찾지 못했어요 | - |
| `not_disclosed` | 소스가 공개하지 않는다는 근거가 있음 | 공개되지 않았어요 | - |
| `archived` | 원문을 받아 무결성 검사 후 불변 보관함 | 원문 확보 | fetched, integrity_checked |

## `archive_reproduction` 보관본 재현 결과

당시 보존한 원본으로 해시·페이지·인용·추출 결과를 다시 확인한 결과. 현재 출처의 변경과 무관하다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `reproduced` | 원본 바이트 해시 일치, 인용이 다시 추출한 해당 페이지에 있음, 고정한 파생 명세의 해시·원본 연결·출력 파일 존재와 해시가 맞고, 명세의 출력 전부를 같은 버전 도구로 다시 만들어 바이트 일치 | (화면에 직접 표시 안 함) | - |
| `hash_mismatch` | 보관 객체의 바이트가 기록된 해시와 다름(보관소 손상 또는 잘못된 객체) | (화면에 직접 표시 안 함) | - |
| `quote_mismatch` | 원본은 맞으나 인용을 다시 추출한 페이지에서 찾지 못함 | (화면에 직접 표시 안 함) | - |
| `derived_record_invalid` | 파생 기록이 깨짐: 고정한 명세가 없거나 해시가 다름, 명세가 다른 원본을 가리킴, 명세의 출력 파일이 없거나 해시가 다름, 명세에 없는 출력이 있음. 실패 | (화면에 직접 표시 안 함) | - |
| `derived_mismatch` | 원본·인용은 맞으나 보존한 파생 결과와 재생성 결과가 다름. 실패 | (화면에 직접 표시 안 함) | - |
| `derived_unverified` | 원본·인용·파생 기록은 맞으나 출력 일부를 재생성으로 비교하지 못함(재생성 도구 없음, 도구 버전 다름, 재실행 안 함), 또는 검증할 명세가 고정되지 않았거나 파생 저장소가 지정되지 않음. 재현 완료가 아니다 | (화면에 직접 표시 안 함) | - |
| `missing` | 보관소에서 원본을 찾지 못함 | (화면에 직접 표시 안 함) | - |
| `ocr_not_rerun` | 스캔본의 해시는 확인했으나 OCR을 다시 돌리지 않음. 재현 완료가 아니다 | (화면에 직접 표시 안 함) | - |

## `source_change` 현재 출처 변경 감지

원 URL의 현재 문서가 마지막 관측과 같은가. 바뀌었으면 새 원본으로 추가하고 별도 검수 후 새 릴리스에 반영한다. 과거 원본을 교체하거나 과거 검증을 실패로 바꾸지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `unchanged_bytes` | 바이트 해시가 마지막 관측과 같음 | (화면에 직접 표시 안 함) | - |
| `bytes_changed_content_same` | 바이트는 다르고 정규화 본문 해시(보조 지표)는 같음. 바이트 일치가 아니다. 새 원본으로 보존한다 | (화면에 직접 표시 안 함) | - |
| `changed` | 내용이 바뀐 새 버전 후보. 새 원본으로 보존하고 검수 대기 | (화면에 직접 표시 안 함) | - |
| `fetch_failed` | 받지 못함(차단·끊김·오류). 변경 여부 미확인 | (화면에 직접 표시 안 함) | - |

## `entity_evidence` 기관 존재 근거

이 기관이 대상이라는 근거가 몇 개의 서로 다른 기관 출처에서 나왔는가(같은 기관의 여러 페이지는 하나로 셈)

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `two_or_more_sources` | 서로 다른 기관 출처 2곳 이상 | (화면에 직접 표시 안 함) | verified_2_sources |
| `one_source` | 기관 출처 1곳 | (화면에 직접 표시 안 함) | verified_1_source |
| `seed` | 가져온 페이지에 없음. 기억 기반 후보로 분모에 넣지 않음 | (화면에 직접 표시 안 함) | unverified_seed |

## `host_access` 호스트 접근 결과

이 환경에서 요청했을 때의 결과. acquisition_status로 요약된다(대응은 maps_to)

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 | 수집 상태로 |
|---|---|---|---|---|
| `not_checked` | 요청하지 않음 | (화면에 직접 표시 안 함) | - | `unqueried` |
| `reachable` | 정상 응답, 내용 확인 | (화면에 직접 표시 안 함) | - | `unqueried` |
| `js_shell` | 정상 응답이지만 JS 로더뿐이라 정적 수집 불가 | (화면에 직접 표시 안 함) | 200_js_shell | `failed` |
| `geo_blocked` | 해외 IP 차단 안내 | (화면에 직접 표시 안 함) | 200_geoblock_notice | `blocked` |
| `service_outage` | 점검·장애 안내 | (화면에 직접 표시 안 함) | 200_service_outage_notice | `failed` |
| `origin_denied` | 원 서버가 403 등으로 거부 | (화면에 직접 표시 안 함) | 403_origin | `blocked` |
| `rate_limited` | 요청 제한(429) | (화면에 직접 표시 안 함) | 429_rate_limited | `blocked` |
| `connection_reset` | 연결이 끊김 | (화면에 직접 표시 안 함) | - | `failed` |
| `tls_error` | TLS 실패(구식 재협상 등). 검증을 끄지 않음 | (화면에 직접 표시 안 함) | ssl_legacy_renegotiation, tls_handshake_fail | `failed` |
| `timeout` | 시간 초과 | (화면에 직접 표시 안 함) | - | `failed` |
| `empty_reply` | 빈 응답 | (화면에 직접 표시 안 함) | - | `failed` |
| `redirect_loop` | 리다이렉트 순환 | (화면에 직접 표시 안 함) | - | `failed` |
| `proxy_error` | 경유 프록시가 연결하지 못함(502 등) | (화면에 직접 표시 안 함) | proxy_502 | `failed` |

## `pipeline_stage` 처리 단계

마지막으로 완료한 처리 단계. 보류·실패는 pipeline_block 축

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `discovered` | 목록에서 발견함 | (화면에 직접 표시 안 함) | - |
| `archived` | 원문 불변 보관 | (화면에 직접 표시 안 함) | fetched, integrity_checked |
| `parsed` | 구조 복원(페이지·좌표·표) | (화면에 직접 표시 안 함) | - |
| `labeled` | 필드·관계 추출, 참조 해결 포함 | (화면에 직접 표시 안 함) | references_resolved |
| `validated` | AI 검수와 코드 검사 통과 | (화면에 직접 표시 안 함) | - |
| `compiled` | 실행 규칙과 설명 템플릿 생성 | (화면에 직접 표시 안 함) | - |
| `candidate` | 후보 릴리스에 포함, 그림자 비교 중 | (화면에 직접 표시 안 함) | - |
| `released` | 불변 공개 릴리스에 포함 | (화면에 직접 표시 안 함) | - |

## `pipeline_block` 처리 차단

다음 단계로 못 가는 이유

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `none` | 차단 없음 | (화면에 직접 표시 안 함) | - |
| `hold` | 판단 보류(충돌·반례·검사 실패). 근거가 해소되면 재개 | 판단 보류 | quarantined |
| `failed` | 처리 오류. 원인 수정 후 재처리 | 처리 실패 | - |

## `value_state` 필드 값 상태

이 값에 대해 무엇을 알고 있는가. 검수 여부는 review_status 축

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `observed` | 원문에서 직접 읽음 | (화면에 직접 표시 안 함) | verified |
| `derived` | 확인된 다른 값에서 정해진 규칙으로 계산 | (화면에 직접 표시 안 함) | - |
| `not_found` | 조사 범위에서 아직 찾지 못함 | 자료 필요 | unresolved, missing |
| `unreadable` | 원문은 있으나 판독 실패 | 읽지 못했어요 | - |
| `conflicting` | 근거끼리 충돌 | 근거가 서로 달라요 | conflict |
| `not_applicable` | 확인된 근거로 적용 대상이 아님 | 해당 없음 | - |
| `not_disclosed` | 공개되지 않는다는 근거가 있음 | 공개되지 않았어요 | - |

## `review_status` 검수 상태

AI 검수 결과(ADR-0006). 사람 검수 아님

과거 필드 이름: `validation_status` → `review_status`

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `pending` | 검수 대기 | 확인 중 | pending_review |
| `accepted` | AI 승인 정책 통과 | AI 검증 | verified |
| `hold` | 보류(에이전트 불일치·반례·코드 검사 실패·참조 미해결) | 판단 보류 | conflict, quarantined |
| `rejected` | 근거 없음 등으로 기각. 재추출 필요 | (화면에 직접 표시 안 함) | - |

## `clause_path_basis` 조항 경로 근거

조·항·호 번호를 원문 글자에서 읽었는가, 순서·참조로 추정했는가. 추정이면 경로를 근거로 한 자동 매핑을 막는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `printed` | 원문에 인쇄된 번호를 읽음 | (화면에 직접 표시 안 함) | - |
| `inferred` | 번호 글자가 소실되어 순서 세기·본문 참조로 추정함(예: 원문자가 U+F000으로 추출) | (화면에 직접 표시 안 함) | - |

## `relation_type` 관계 유형

그래프 간선의 종류. 모든 간선은 근거 조항을 가진다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `attached_to` | 특약이 주계약(기본계약)에 부가되어 성립 | (화면에 직접 표시 안 함) | - |
| `mandatory_with` | 기본계약 가입 시 반드시 함께 가입(의무부가) | (화면에 직접 표시 안 함) | - |
| `terminates_with` | 상위 계약이 소멸하면 함께 소멸(예외 조건은 predicate) | (화면에 직접 표시 안 함) | - |
| `renewal_bounded_by` | 최종 갱신 종료일·종료나이가 상위 계약에 묶임 | (화면에 직접 표시 안 함) | - |
| `excludes` | 같은 사건을 서로 보장하지 않음(예: 급여 주계약과 비급여 특약) | (화면에 직접 표시 안 함) | - |
| `shares_limit` | 한도·지급일수를 함께 소진 | (화면에 직접 표시 안 함) | - |
| `routes_to` | 면책 예외가 다른 급부로 지급을 넘김(예: 2년 후 자살 → 질병사망) | (화면에 직접 표시 안 함) | - |
| `parameter_from` | 값이 약관 밖 공시 표에서 옴(예: 회사가 정한 간병인지원비용) | (화면에 직접 표시 안 함) | - |
| `defined_by` | 정의·분류표·코드 체계를 참조 | (화면에 직접 표시 안 함) | - |
| `same_benefit_as` | 판매 채널 등만 다른 같은 급부(이름 유사도로 만들지 않음) | (화면에 직접 표시 안 함) | - |

## `amount_form` 금액 표현 형식

원문이 금액을 어떤 형식으로 적었는가. 형식이 다른 금액을 같은 것처럼 합산·환산하지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `fixed_krw` | 원 단위 확정 금액 | (화면에 직접 표시 안 함) | - |
| `rate_of_insured_amount` | 가입금액에 대한 비율이 원문에 있음 | (화면에 직접 표시 안 함) | - |
| `example_amount` | 기준 가입금액 예시 금액만 있음. 비율 환산은 derived | (화면에 직접 표시 안 함) | - |
| `per_unit_krw` | 1일·1회 등 단위당 금액. 횟수·일수와 곱해야 함 | (화면에 직접 표시 안 함) | - |
| `indemnity` | 실제 부담액 기준(실손형). 공제·비율·한도와 함께 씀 | (화면에 직접 표시 안 함) | - |
| `external_parameter` | 약관 밖 공시 표 값(시간에 따라 바뀜) | (화면에 직접 표시 안 함) | - |
| `max_of` | 여러 금액 중 큰 금액(예: 사망보험금과 납입보험료 중 큰 금액) | (화면에 직접 표시 안 함) | - |

## `hold_reason` 보류 사유

왜 보류했는가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `agent_disagreement` | 다른 계열 에이전트끼리 불일치 | 판단 보류 | - |
| `counterexample` | 레드팀이 반례를 찾음 | 판단 보류 | - |
| `quote_mismatch` | 정확 인용이 원문 위치와 다름 | 판단 보류 | - |
| `code_check_failed` | 타입·단위·경계값 등 코드 검사 실패 | 판단 보류 | - |
| `reference_unresolved` | 필수 별표·정의·참조를 못 찾음 | 판단 보류 | - |
| `conflicting_sources` | 약관·요약서 등 근거 간 충돌 | 근거가 서로 달라요 | - |
| `circuit_breaker` | 오류 신고·재추출 불일치 임계 초과로 자동 중단 | 판단 보류 | - |
| `extraction_uncertain` | OCR·표 셀·원문자·분수식 등 추출 결과가 원문 의미를 보존했는지 확인 못 함(숫자·부정어·경계어·단위 포함) | 판단 보류 | - |

## `capability` 기능 자격

무엇을 해도 되는가. 각 기능은 독립이며 하나가 다른 것을 자동으로 켜지 않는다(ADR-0012)

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `search` | 원문 검색·열람 | 원문 보기 | indexed, indexed_only |
| `explain` | 검증된 필드로 쉬운 설명 | (화면에 직접 표시 안 함) | explained, explanation_enabled |
| `compare_conditions` | 같은 비교축으로 조건 비교 | 조건 비교 가능 | comparable, comparison_enabled |
| `compare_price` | 같은 비교 기준으로 가격 비교 | 가격 비교 가능 | - |
| `simulate` | 규칙 엔진으로 상황 계산 | 가정 계산 가능 | simulatable, simulation_enabled, scenario_ready |
| `quote` | 개인 견적(스켈레톤) | (화면에 직접 표시 안 함) | quotable, quote_verified |

## `capability_state` 기능 자격 상태

켜졌는가. 꺼졌으면 막은 이유를 함께 저장

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `enabled` | 필요한 필드·근거·검수가 갖춰짐 | (화면에 직접 표시 안 함) | - |
| `blocked` | 필요한 것이 빠졌거나 보류. 사유 목록을 함께 저장 | (화면에 직접 표시 안 함) | - |

## `display_status` 화면 데이터 상태

value_state·review_status·사용자 입력에서 서버가 계산하는 표시 상태. 저장하지 않고 파생한다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `confirmed` | 값이 observed/derived이고 review_status=accepted | 조건 확인됨 | - |
| `input_missing` | 판단에 필요한 사용자 입력이 없음 | 입력 필요 | confirm_input |
| `data_missing` | 원문·계약의 필수 근거가 없음. 0원 아님 | 자료 필요 | unverified |
| `under_review` | 검수 대기 중 | 확인 중 | - |
| `hold` | 보류 | 판단 보류 | - |
| `not_applicable` | 확인된 조건상 해당 없음 | 해당 없음 | - |

## `plan_action` 초안 행동

사용자가 이 초안에서 무엇을 하려는가. AI가 정답으로 지정하지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `keep` | 이번 초안에서 변경하지 않음 | 유지 | - |
| `add` | 사용자가 고른 추가 후보 | 추가 검토 | add_review, review_add |
| `remove` | 사용자가 고른 제외 후보 | 제외 검토 | review_reduce |
| `modify` | 사용자가 고른 금액·구성 변경 후보 | 변경 검토 | - |

## `row_label` 행 라벨

미해결 항목(input_missing·data_missing·hold)이 있으면 needs_condition, 없으면 plan_action 문구

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `needs_condition` | 해결할 질문이 있음. 저장값이 아니라 파생 | 조건 확인 | - |
| `from_plan_action` | plan_action의 screen_ko를 그대로 표시 | (화면에 직접 표시 안 함) | - |

## `tri` 3값

Kleene 3값 논리

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `true` | 참 | (화면에 직접 표시 안 함) | - |
| `false` | 거짓 | (화면에 직접 표시 안 함) | - |
| `unknown` | 모름. 0이나 거짓으로 바꾸지 않음 | (화면에 직접 표시 안 함) | - |

## `payout` 지급 판정

규칙을 입력 가정에 적용한 결과. 보험사 지급 결정이 아님

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `not_payable` | 확인된 조건상 지급 대상 아님 | 이 조건에서는 지급 대상이 아니에요 | - |
| `payable` | 지급 조건 충족(금액은 amount_kind) | 이 조건에서 지급 대상이에요 | - |
| `undetermined` | 필요한 사실이 없어 판단 불가 | 판단에 필요한 정보가 부족해요 | - |

## `contract_effect` 계약 효과

지급 판정과 별도로 규칙이 계약 자체에 미치는 효과. rule-0.2의 규칙 선언에서 생략하면 none

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `none` | 규칙에 선언된 계약 효과 없음 | (화면에 직접 표시 안 함) | - |
| `void_refund_premium` | 계약 무효 및 보험료 반환 | (화면에 직접 표시 안 함) | - |
| `terminated_pay_reserve` | 보험기간 중 피보험자가 사망하면 보험회사가 사망 당시의 계약자적립액을 지급하고 계약은 소멸함 | (화면에 직접 표시 안 함) | - |

## `contract_effect_kind` 계약 효과 판정

규칙 평가 결과에서 계약 효과가 적용되는지 나타내는 구분

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `none` | 계약 효과 선언이 없거나 지급 자격이 성립하지 않아 적용되는 효과가 없음 | (화면에 직접 표시 안 함) | - |
| `applies` | 지급 자격이 성립해 effect에 담긴 계약 효과가 적용됨 | (화면에 직접 표시 안 함) | - |
| `undetermined` | 지급 자격이 미정이며 성립하면 적용될 계약 효과를 conditional_effect에 보존함 | (화면에 직접 표시 안 함) | - |

## `amount_kind` 금액 형태

금액이 하나인가, 범위인가, 모르는가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `exact` | 단일 금액 | (화면에 직접 표시 안 함) | - |
| `range` | 반올림 미지정 등으로 하한~상한 | (화면에 직접 표시 안 함) | - |
| `unknown` | 금액을 정할 수 없음 | 금액 확인 필요 | - |

## `calculation_issue_code` 금액 계산 보류 사유

값이 주어졌으나 연산의 결과를 정할 수 없는 이유

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `zero_denominator` | 분모가 0으로 확인돼 나눗셈의 결과를 정할 수 없음 | 나눌 기준이 0이라 금액을 계산할 수 없어요 | - |

## `price_basis` 가격 근거

이 가격이 어떤 종류의 근거인가. 신뢰 순위가 아니다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `illustrative` | 공시된 명시 조건의 예시 보험료 | 공시 예시 | public_disclosed |
| `table_derived` | 공개 요율·산식을 모두 확보해 재현 | 요율표 재현 | - |
| `contract_observed` | 가입내역 PDF에서 확인한 내 계약 납입액 | 내 계약 납입액 | contract_actual |
| `quoted` | 개인 견적(스켈레톤) | 내 견적 | personal_quote |

쓰지 않는 값: estimated, estimated_range

## `derivation_kind` 가격 파생 방식

가격 근거(price_basis)와 별개로, 표시 금액을 어떤 계산으로 얻었는지 기록한다. 원문이 직접 공시한 값은 none이며, 파생값은 입력·계산·반올림을 재현할 수 있어야 한다. 연납÷12는 monthly로 저장하지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `none` | 계산 변환 없이 원문이 직접 공시한 값 | (화면에 직접 표시 안 함) | - |
| `rate_table_reproduction` | 공개 요율표·산식 전체를 확보해 원문의 계산을 그대로 재현. 요율표 재현 산출물과 재현 기록이 필요하다 | 요율표 재현 | - |
| `period_total_over_count` | 원문이 공시한 기간 합계를 같은 주기의 납입 횟수로 나눈 값. 나누어떨어지지 않으면 선언한 반올림이 필요하며, 주기·횟수·반올림이 모두 확인될 때만 같은 주기 비교에 쓴다 | 공시 예시에서 계산 | - |
| `annual_over_12` | 연납 보험료를 12로 나눈 월평균. 월납이 아니므로 월납과 정렬·합산하지 않고 비교 자격을 두지 않는다 | 월평균(연납÷12) | - |

## `price_unavailable_reason` 가격 미확인 사유

가격을 보여줄 수 없는 이유. 0원·예산 초과로 바꾸지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `unqueried` | 아직 조회하지 않음 | 가격 미확인 · 아직 확인 전 | - |
| `blocked` | 소스 접근 차단 | 가격 미확인 · 접근 막힘 | - |
| `failed` | 수집 실패 | 가격 미확인 · 가져오지 못함 | - |
| `not_found` | 찾지 못함 | 가격 미확인 · 찾지 못함 | - |
| `not_disclosed` | 공개되지 않는다는 근거 있음 | 가격 미확인 · 공개되지 않음 | - |
| `unreadable` | 판독 실패 | 가격 미확인 · 읽지 못함 | - |
| `conflicting` | 근거 충돌 | 가격 미확인 · 근거 충돌 | conflict |
| `under_review` | 검수 대기 | 가격 미확인 · 확인 중 | pending_review |
| `hold` | 보류 | 가격 미확인 · 판단 보류 | - |
| `condition_mismatch` | 공개된 조건이 비교 기준과 달라 적용 불가 | 가격 미확인 · 조건이 달라요 | - |

## `freshness` 최신성

정책 기한 안에 다시 확인했는가. 값의 존재와 별개 축

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `fresh` | 기한 안에 확인 | (화면에 직접 표시 안 함) | - |
| `stale` | 기한을 넘김. 마지막 검증값을 유지하고 경고 | 확인일이 오래됐어요 | - |

## `policy_holdings_status` 가입내역 상태

이 프로필의 기존 계약을 얼마나 알고 있는가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `confirmed` | PDF를 올리고 사용자가 추출 내용을 확인함 | 확인된 가입내역 | uploaded |
| `pending_confirmation` | PDF를 올렸으나 확인 전. 계산에 쓰지 않음 | 확인 전 | unconfirmed |
| `none_declared` | 사용자가 '보험 없음'이라고 답함 | 보험 없음(본인 답변) | none |
| `unknown` | 모름(대신 보는 경우 흔함). 0으로 보지 않음 | 아직 모름 | - |
| `skipped` | 지금은 안 올림 | 아직 안 올렸어요 | - |

## `contract_version_match` 계약 버전 매칭

내 계약이 어느 상품 버전인지

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `matched` | 하나로 확정 | (화면에 직접 표시 안 함) | - |
| `ambiguous` | 후보가 여럿. 개인 계산 차단 | 상품 버전 확인 필요 | - |
| `unmatched` | 분모에 없음. 분모 누락 신호 | 아직 수집하지 않은 상품이에요 | - |

## `sensitivity` 민감도

저장·권한·로그 경계. 파생물로 상속된다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `public_product` | 공시 상품 데이터 | (화면에 직접 표시 안 함) | - |
| `private_policy` | 사용자 계약 정보 | (화면에 직접 표시 안 함) | - |
| `private_health` | 건강·가족력 | (화면에 직접 표시 안 함) | - |
| `genetic_private` | DNA와 그 파생정보. 보험사·설계사 전달 금지 | (화면에 직접 표시 안 함) | - |

## `criticality` 중요도

결과를 바꾸면 c0로 승격

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `c0` | 지급 여부·금액·기산점·면책·감액·정의·한도·상품 버전·가격 조건 | (화면에 직접 표시 안 함) | C0 |
| `c1` | 관계·갱신 등 | (화면에 직접 표시 안 함) | C1 |
| `c2` | 검색 태그·서식 | (화면에 직접 표시 안 함) | C2 |

## `diff_group` 차이 묶음

네 묶음은 같은 시각 비중으로 보인다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `added` | 새로 생기거나 늘어나는 것 | 추가되는 것 | - |
| `reduced` | 사라지거나 줄거나 새로 붙는 제한 | 줄어드는 것 | - |
| `unchanged` | 그대로인 것 | 그대로인 것 | - |
| `cost_and_unknown` | 비용 차이와 미확인 | 비용과 미확인 | - |

## `diff_type` 차이 유형

각 유형은 하나의 diff_group에 속한다(group 필드)

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 | 묶음 |
|---|---|---|---|---|
| `gain_coverage` | 새로 생기는 보장 | (화면에 직접 표시 안 함) | - | `added` |
| `gain_amount` | 금액 증가 | (화면에 직접 표시 안 함) | - | `added` |
| `lose_coverage` | 사라지는 보장 | (화면에 직접 표시 안 함) | - | `reduced` |
| `lose_amount` | 금액 감소 | (화면에 직접 표시 안 함) | - | `reduced` |
| `new_waiting` | 면책기간 새로 시작·재시작 | (화면에 직접 표시 안 함) | - | `reduced` |
| `new_reduction` | 감액기간·감액률 적용 | (화면에 직접 표시 안 함) | - | `reduced` |
| `new_exclusion` | 새 제외 조건 | (화면에 직접 표시 안 함) | - | `reduced` |
| `term_change` | 보장 종료가 앞당겨짐 | (화면에 직접 표시 안 함) | - | `reduced` |
| `limit_change` | 한도·횟수 축소 | (화면에 직접 표시 안 함) | - | `reduced` |
| `surrender_loss` | 해지 시 환급금 손실 | (화면에 직접 표시 안 함) | - | `reduced` |
| `unchanged` | 변하지 않는 보장·조건 | (화면에 직접 표시 안 함) | - | `unchanged` |
| `renewal_change` | 갱신 구조 변화, 갱신 시 보험료 변동 가능 | (화면에 직접 표시 안 함) | - | `cost_and_unknown` |
| `price_basis_diff` | 가격 기준이 달라 절감액 계산 불가 | (화면에 직접 표시 안 함) | - | `cost_and_unknown` |
| `underwriting_unknown` | 인수 심사에 따라 달라질 수 있음 | (화면에 직접 표시 안 함) | - | `cost_and_unknown` |
| `unknown` | 원문·가격 미확인 | (화면에 직접 표시 안 함) | - | `cost_and_unknown` |

## `doc_role` 문서 역할

이 문서가 무엇인가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `terms` | 보통약관·주계약 약관 | 약관 | official_terms |
| `rider_terms` | 특약 약관 | 특약 약관 | - |
| `annex` | 별표·부표(질병분류표·수술분류표 등) | 별표 | - |
| `business_method` | 사업방법서 | 사업방법서 | - |
| `summary` | 상품요약서 | 상품요약서 | - |
| `price_table` | 보험료 예시표·보험료표 | 보험료표 | price_example |
| `standard_terms` | 감독규정의 표준약관 | 표준약관 | - |
| `disclosure_page` | 공시 웹페이지 | 공시 페이지 | - |
| `notice` | 개정·판매중지 공지 | 공지 | - |
| `disclosure_list` | 공시 목록(공시 행·회사 목록처럼 판매 구성과 판의 대응을 관측하는 문서 구획) | 공시 목록 | - |
| `guide_page` | 상품 안내 쪽(상품안내 표 등 교차 확인에 쓰는 구획) | 안내 쪽 | - |

## `sale_status` 판매 상태

판매 중인가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `on_sale` | 판매 중 | 판매 중 | - |
| `discontinued` | 판매 중지(기존 계약 해석에 필요) | 판매 중지 | - |
| `unknown` | 판매 상태 미확인 | 판매 상태 미확인 | - |

## `publication_state` 규칙 공개 상태

규칙의 공개 상태. 원문 출처(합성·실제 조항)를 구분하는 축이 아님

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `fixture_only` | 시험·설계 검증 전용 규칙. 합성 규칙과 실제 조항 기반 검증 규칙을 포함하며 서비스 데이터가 아님. 근거·릴리스 없이 허용 | (화면에 직접 표시 안 함) | - |
| `candidate` | 후보 릴리스 | (화면에 직접 표시 안 함) | - |
| `released` | 공개 릴리스 | (화면에 직접 표시 안 함) | published |

## `evidence_role` 근거 역할

주장이 이 근거에 어떻게 기대는가. basis는 약관 조항 근거로 C0 내용 주장이 accepted 되려면 필수다. 요약서·공시·안내 쪽만으로는 accepted가 될 수 없다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `basis` | 약관 구획(보통약관·특약 약관·별표)의 조항으로, 그 구획이 accepted realizes로 약관 본문 판에 이어진 것. C0 내용 주장의 필수 근거 | 약관 근거 | - |
| `cross_check` | 상품요약서·사업방법서·공시·상품안내 표처럼 교차 확인에만 쓰는 근거. 단독으로는 accepted가 될 수 없음 | 교차 확인 | - |
| `observation` | 공시 행·회사 목록·문서 구획(본문 지문)처럼 구조 주장(판매 구성과 판의 대응, 구획과 판의 대응)을 세우는 관측 근거 | 관측 기록 | - |

## `scope_relation` 범위 관계

두 질병 범주의 범위가 어떻게 겹치는가. 양쪽 코드 집합에서 계산한 값만 쓴다. 이름으로 추정하지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `same_scope` | 두 범주의 코드 집합이 같음 | 같은 범위 | - |
| `narrower` | 관계의 주어 범주가 대상 범주보다 좁음(코드 집합이 포함됨) | 더 좁은 범위 | - |
| `broader` | 관계의 주어 범주가 대상 범주보다 넓음(코드 집합이 포함함) | 더 넓은 범위 | - |
| `overlaps` | 두 코드 집합이 일부만 겹침 | 일부 겹치는 범위 | - |
| `disjoint` | 두 코드 집합이 겹치지 않음 | 겹치지 않는 범위 | - |
| `not_comparable` | 정의나 코드 집합을 확정하지 못해 계산할 수 없음. 출처 주장은 hold이고 accepted가 될 수 없음 | 정의를 확인하지 못해 비교할 수 없어요 | - |

## `correction_reason` 정정 사유

이전 판을 대체하는 새 판을 만든 이유. 정정은 고치지 않고 새 판 + supersedes로 남긴다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `error_correction` | 오류 정정: 이전 판이 틀렸음 | 오류를 바로잡았어요 | - |
| `source_changed` | 출처 변경: 근거로 삼은 출처가 바뀜 | 출처가 바뀌었어요 | - |
| `interpretation_improved` | 해석 개선: 같은 근거를 더 정확히 해석함 | 해석을 다듬었어요 | - |
| `rule_changed` | 규칙 변경: 적용하는 규칙이 바뀜 | 규칙이 바뀌었어요 | - |

## `assertion_origin` 주장 출처 구분

주장을 만든 경로. fixture는 시험 전용이며 accepted가 될 수 없고 서비스 릴리스에 들어갈 수 없다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `pipeline` | 수집·추출 파이프라인이 만든 주장 | 수집한 자료 기반 | - |
| `fixture` | 시험 전용 자료에서 만든 주장. pending·hold·rejected만 가능 | 시험용 자료 | - |

## `fact_source` 정보 출처

개인 계약 정보가 어디서 왔는가. 확인 여부(policy_holdings_status)·실제/가정(fact_kind)과 섞지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `pdf_extracted` | 사용자가 올린 문서(PDF)에서 추출함 | 올리신 문서에서 읽었어요 | - |
| `user_stated` | 사용자가 직접 입력함 | 직접 입력하셨어요 | - |
| `user_confirmed_extract` | 문서에서 추출한 값을 사용자가 확인함 | 문서에서 읽고 직접 확인하셨어요 | - |
| `assumed` | 사용자 가정 등 실제 확인된 값이 아님 | 가정한 값이에요 | - |
| `release_derived` | 공개 지식 릴리스에서 가져옴 | 공개된 상품 정보에서 가져왔어요 | - |

## `fact_kind` 실제·가정 구분

그 값이 실제 계약의 사실인가, 가정인가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `actual` | 실제 계약의 사실 | 실제 가입 내용 | - |
| `hypothetical` | 가정한 값(가입 전 검토·시나리오 등) | 가정한 내용 | - |

## `confirm_party` 확인 주체

그 값을 누가 확인했는가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `user` | 사용자가 확인함 | 직접 확인하셨어요 | - |
| `insurer` | 보험사가 확인함 | 보험사가 확인했어요 | - |
| `document` | 문서(증권·약관 등)가 근거임 | 문서로 확인했어요 | - |
| `none` | 아직 확인한 주체가 없음 | 아직 확인되지 않았어요 | - |

## `error_class` 오류 클래스

오류 코드 ONJ-<구역>-<클래스 1자>-<번호>의 클래스. 미확인·보류·판단 불가는 오류가 아니라 정상 결과이며 이 축을 쓰지 않는다. 오류 코드의 클래스 문자는 각 값 정의에 적는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `validation` | 입력 검증 실패(V). 예: 알 수 없는 enum 값 | 입력을 확인해 주세요 | - |
| `auth` | 인증·권한 실패(A). 다른 프로필·계정의 자료는 존재 여부도 알리지 않는다(ONJ-PS-A-030) | 요청하신 내용을 열 수 없어요 | - |
| `not_found` | 대상 없음(N). 예: release_id 없음 | 찾을 수 없어요 | - |
| `state_conflict` | 상태 충돌(S). 예: 멱등 키 재사용, 릴리스 철회 | 지금 상태와 맞지 않아요 | - |
| `limit` | 한도 초과(L). 예: 요청 제한, 비용 상한 | 잠시 후 다시 시도해 주세요 | - |
| `unsupported` | 미지원(U). 예: 엔진 미지원 의미론, 범위 밖 날짜 | 아직 지원하지 않아요 | - |
| `internal` | 내부 오류(X) | 일시적인 문제가 생겼어요 | - |
| `timeout` | 타임아웃(T). 지급 불가로 바꾸지 않고 마지막 성공 결과와 실패 사실을 보임 | 응답이 늦어지고 있어요 | - |

## `usage_restriction` 사용 제한

오류에 따라 결과를 어디까지 쓸 수 있는가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `none` | 제한 없음 | 제한 없음 | - |
| `hold` | 보류: 기댄 릴리스·판에 사용 제한 공지가 있어 새 계산에는 쓰지 않음. 저장된 결과는 reproducible=true로 재현·표시된다 | 새 계산에는 쓰지 않아요 | - |
| `circuit_breaker` | 회로 차단: 오류가 반복되어 해당 범위(규칙·회사·개념)의 새 계산을 자동으로 멈춤(ops.circuit_breaker.tripped/reset). 저장된 결과는 재현된다 | 일시적으로 새 계산을 멈췄어요 | - |

## `knowledge_freshness` 지식 최신성

결과가 기댄 지식(릴리스·주장·기준 판)이 지금도 유효한가. 입력 최신성(freshness)과 다른 축이다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `fresh` | 기댄 지식이 최신임 | 최신 정보예요 | - |
| `stale` | 기댄 지식(릴리스·주장·기준 판)이 정정됨. 정정된 기준 판에 의존한 결과도 해당. 오래됨(기한 경과)은 입력 최신성 freshness.stale의 몫 | 기준이 된 정보가 정정됐어요 | - |
| `withdrawn` | 기댄 지식이 철회됨 | 철회된 정보예요 | - |

## `need_verdict` 필요성 판단 결과

추가 가입 필요성 판단의 결과. 네 값 모두 정상 결과이며 종합 점수·순위는 만들지 않는다. 가족력만으로 review_add가 나오지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `keep` | 유지 | 유지 | - |
| `no_add` | 추가 가입 없음 | 추가 가입 없음 | - |
| `hold` | 보류: 결론을 바꾸는 입력이 비어 있음 | 판단 보류 | - |
| `review_add` | 추가 검토 | 추가 검토 | - |

## `criterion_source_kind` 기준 출처 종류

판단 기준 판의 출처가 어떤 종류인가. 출처가 없는 판은 기준 릴리스에 들어가지 못한다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `public_statistic` | 공공 통계 | 공공 통계 | - |
| `statute` | 법령 | 법령 | - |
| `regulator_notice` | 감독 고시 | 감독 고시 | - |
| `terms_fact` | 약관 사실 | 약관 내용 | - |
| `editorial` | 온전의 편집 판단. 참고 통계로 표시하지 않는다 | 온전의 판단 | - |

## `input_type` 규칙 입력 타입

규칙 DSL 입력 선언의 타입. rule-0.1은 앞의 다섯 타입, rule-0.2는 class_money_list도 허용한다. 알 수 없는 타입은 로드에서 거부한다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `bool` | 참·거짓 입력 | (화면에 직접 표시 안 함) | - |
| `int` | 정수 입력 | (화면에 직접 표시 안 함) | - |
| `money_krw` | 정수 원 금액 입력 | (화면에 직접 표시 안 함) | - |
| `date` | 달력 날짜 입력 | (화면에 직접 표시 안 함) | - |
| `string` | 문자열 입력 | (화면에 직접 표시 안 함) | - |
| `class_money_list` | rule-0.2: class별 금액 사건 목록. krw가 null이면 그 항목의 금액은 모름 | (화면에 직접 표시 안 함) | - |

## `rounding` 규칙 금액 반올림

multiply_rate·pro_rata·divide_count의 명시적 반올림 방식. 양의 정수 원 단위 unit과 함께 필수다. rule-0.1과 rule-0.2에서 같은 값을 쓴다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `floor` | 지정 단위로 내림 | (화면에 직접 표시 안 함) | - |
| `ceil` | 지정 단위로 올림 | (화면에 직접 표시 안 함) | - |
| `half_up` | 가장 가까운 지정 단위로 반올림하며 정확한 절반은 올림 | (화면에 직접 표시 안 함) | - |
| `half_even` | 가장 가까운 지정 단위로 반올림하며 정확한 절반은 짝수 배수로 반올림 | (화면에 직접 표시 안 함) | - |
| `unspecified` | 원문에 반올림 방식이 없음. 내림~올림 범위를 보존하며 두 값이 같으면 정확한 금액으로 축약 | (화면에 직접 표시 안 함) | - |

## `duration_unit` 규칙 날짜 기간 단위

date_add의 달력 기간 단위. rule-0.1과 rule-0.2에서 같은 값을 쓴다. calendar_month·calendar_year는 month_end=clamp가 필수이고 day에는 month_end를 허용하지 않는다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `day` | 일 단위 날짜 이동 | (화면에 직접 표시 안 함) | - |
| `calendar_month` | 달력 월 단위 날짜 이동. 대상 월에 같은 일이 없으면 말일로 맞춤 | (화면에 직접 표시 안 함) | - |
| `calendar_year` | 달력 년 단위 날짜 이동. 대상 년에 같은 월일이 없으면 해당 월 말일로 맞춤 | (화면에 직접 표시 안 함) | - |

## `rule_operator` 규칙 DSL 연산자

규칙 로더가 허용하는 식 객체의 키. 리터럴 생성자·input·세 키 if 형식도 포함하며 then·else는 if의 구조 키다. rule-0.2 전용 여섯 연산은 각 정의에 표시한다. multiply 등 목록 밖 키는 로드에서 거부한다

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `all` | 불리언 식 목록의 3값 논리 AND | (화면에 직접 표시 안 함) | - |
| `any` | 불리언 식 목록의 3값 논리 OR | (화면에 직접 표시 안 함) | - |
| `not` | 불리언 식의 3값 논리 부정 | (화면에 직접 표시 안 함) | - |
| `eq` | 같은 타입인 두 값의 같음 비교 | (화면에 직접 표시 안 함) | - |
| `ne` | 같은 타입인 두 값의 다름 비교 | (화면에 직접 표시 안 함) | - |
| `lt` | 같은 타입인 두 값의 미만 비교 | (화면에 직접 표시 안 함) | - |
| `lte` | 같은 타입인 두 값의 이하 비교 | (화면에 직접 표시 안 함) | - |
| `gt` | 같은 타입인 두 값의 초과 비교 | (화면에 직접 표시 안 함) | - |
| `gte` | 같은 타입인 두 값의 이상 비교 | (화면에 직접 표시 안 함) | - |
| `if` | if·then·else 세 키 객체의 조건 분기. 두 가지의 타입이 같아야 한다 | (화면에 직접 표시 안 함) | - |
| `input` | 선언된 입력 이름 참조 | (화면에 직접 표시 안 함) | - |
| `str` | 명시적 문자열 리터럴. rule-0.1·rule-0.2에서 JSON 문자열만 허용하며 입력 이름 조회·요율 변환·공백 제거·유니코드 정규화를 하지 않는다 | (화면에 직접 표시 안 함) | - |
| `rate` | 음이 아닌 십진 문자열 요율 리터럴 | (화면에 직접 표시 안 함) | - |
| `krw` | 음이 아닌 정수 원 금액 리터럴 | (화면에 직접 표시 안 함) | - |
| `date` | 지원 범위 내 YYYY-MM-DD 날짜 리터럴 | (화면에 직접 표시 안 함) | - |
| `multiply_rate` | 금액에 요율을 곱함. 반올림·원 단위를 명시 | (화면에 직접 표시 안 함) | - |
| `add` | 금액 목록의 합 | (화면에 직접 표시 안 함) | - |
| `min` | 금액 목록의 최솟값 | (화면에 직접 표시 안 함) | - |
| `max` | 금액 목록의 최댓값 | (화면에 직접 표시 안 함) | - |
| `apply_cap` | 금액에 상한 적용 | (화면에 직접 표시 안 함) | - |
| `days_between` | 두 날짜 사이 일수. 시작일·종료일 포함 여부를 명시 | (화면에 직접 표시 안 함) | - |
| `date_add` | 날짜에 명시된 단위의 기간을 더함 | (화면에 직접 표시 안 함) | - |
| `multiply_count` | rule-0.2: 금액에 음이 아닌 정수 횟수를 곱함 | (화면에 직접 표시 안 함) | - |
| `subtract_floor0` | rule-0.2: 두 금액의 차를 0 이상으로 제한 | (화면에 직접 표시 안 함) | - |
| `pro_rata` | rule-0.2: 금액을 부분/전체 비율로 배분. 반올림·원 단위를 명시 | (화면에 직접 표시 안 함) | - |
| `divide_count` | rule-0.2: 금액을 정수 횟수로 균등 배분. 반올림·원 단위를 명시 | (화면에 직접 표시 안 함) | - |
| `anniversary_band` | rule-0.2: 두 날짜의 경과 만 연수와 명시적 경계 규칙으로 구간 요율 선택 | (화면에 직접 표시 안 함) | - |
| `max_over` | rule-0.2: class_money_list에서 같은 class의 최고 금액을 고른 뒤 class 간 합산 | (화면에 직접 표시 안 함) | - |

## `evidence_kind` 근거 종류

금액이나 비교 항목의 근거가 어디에서 왔는가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `terms` | 보험 약관의 조항에 근거함 | 약관 근거 | - |
| `summary` | 상품 요약서에 근거함. 해당 상황에 적용되는지는 확인되지 않음 | 요약서 근거 | - |
| `disclosure` | 보험사가 공시한 자료에 근거함 | 공시 자료 근거 | - |
| `user_input` | 사용자가 입력한 내용에 근거함 | 직접 입력한 내용 | - |

## `applicability` 적용 여부

해당 조건이 이 상황에 적용되는지 확인했는가

| 저장값 | 개념 | 화면 문구 | 폐기된 표기 |
|---|---|---|---|
| `applies` | 이 상황에 적용된다고 확인함 | 적용돼요 | - |
| `not_applies` | 이 상황에 적용되지 않는다고 확인함 | 적용되지 않아요 | - |
| `unverified` | 이 상황에 적용되는지 확인하지 못함 | 적용 여부 확인 필요 | - |

## 시각 필드

| 필드 | 개념 | 폐기된 표기 |
|---|---|---|
| `source_published_at` | 소스가 밝힌 게시 시각 | - |
| `source_as_of` | 소스가 밝힌 기준일(가격 등) | - |
| `observed_at` | 우리가 관측한 시각 | seen_at, fetched_at |
| `effective_from` | 적용 시작(valid time) | valid_from |
| `effective_to` | 적용 종료(valid time) | valid_to |
| `recorded_at` | 시스템이 알게 된 시각 | - |
| `released_at` | 릴리스 공개 시각 | - |
