# T-CT-09 계약 어휘 근거 조사

계약 0.2.0, 어휘 1.12.0. 대기 14축 20필드. 계약 효과 2축은 DEC-CANON-AUDIT7-CONTRACT-EFFECT로 1.11.0에서 승격됐다.

상태는 보류다. 대기 축 전체에 대한 정본 변경 승인 기록이 없다. BLUEPRINT §10.2에 따라 축과 값의 근거, 기존 전송값 매핑 및 화면 문구를 명시한 canon_change_approval, 단독 변경·즉시 감리·독립 검토·사용자 병합 지시가 필요하다. 이미 승인된 두 축의 결정을 나머지 축으로 확대할 수 없다.

## 필드별 전송값

스키마 경로는 `packages/schemas/json/`, 예시 경로는 `packages/schemas/codegen/tests/fixtures/` 기준이다. 예시는 유형을 따라 읽은 합성 전송 자료다. — 표시는 해당 유형의 예시가 없다. 선택 필드의 생략과 null 허용은 별도다.

| 축 | 필드 | 스키마 | 필수성 | null | 예시 전송값 |
|---|---|---|---|---|---|
| `blocked_reason` | `BlockedBy.reason` | scenario_result.schema.json | 필수 | 금지 | `edition_identity_unconfirmed` |
| `blocked_reason` | `PublicBlockedBy.reason` | public_scenario_result.schema.json | 필수 | 금지 | `edition_identity_unconfirmed` |
| `chain_level` | `ChainStep.level` | evidence_view.schema.json | 필수 | 금지 | `clause`, `raw`, `segment`, `source` |
| `contract_effect` | `ContractEffectResult.conditional_effect` | evaluation_result.schema.json | 선택 | 금지 | `terminated_pay_reserve` |
| `contract_effect` | `ContractEffectResult.effect` | evaluation_result.schema.json | 선택 | 금지 | `void_refund_premium` |
| `contract_effect` | `Rule.contract_effect` | rule.schema.json | 선택 | 금지 | — |
| `contract_effect_kind` | `ContractEffectResult.kind` | evaluation_result.schema.json | 필수 | 금지 | `applies`, `none`, `undetermined` |
| `dependency_producer` | `ConclusionDependency.produced_by` | common.schema.json | 필수 | 금지 | `need_assessment` |
| `dependency_state` | `DependencyInfo.dependency_state` | common.schema.json | 필수 | 금지 | — |
| `dependency_state` | `DependencyStatus.dependency_state` | common.schema.json | 필수 | 금지 | `held`, `kept` |
| `dependency_state` | `PublicNeedDependency.dependency_state` | public_need_result.schema.json | 필수 | 금지 | `held` |
| `detail_layer` | `DetailLayer.layer` | coverage_detail.schema.json | 필수 | 금지 | `what_is_covered`, `when_not_paid` |
| `judged_by` | `InputJudgement.judged_by` | scenario_result.schema.json | 필수 | 금지 | `input_stage` |
| `judged_by` | `PublicInputJudgement.judged_by` | public_scenario_result.schema.json | 필수 | 금지 | `input_stage` |
| `line_kind` | `ViewLine.kind` | common.schema.json | 선택 | 금지 | `waiting` |
| `not_comparable_reason` | `NotComparableReason.reason` | compare_view.schema.json | 필수 | 금지 | `terms_missing` |
| `overlap_state` | `PublicUnknownOverlap.state` | public_need_result.schema.json | 필수 | 금지 | `input_missing`, `not_found` |
| `overlap_state` | `UnknownOverlap.state` | common.schema.json | 필수 | 금지 | `ambiguous`, `input_missing` |
| `package_binding` | `PremiumObservation.package_binding` | premium_observation.schema.json | 선택 | 금지 | `source_bundle` |
| `payment_cycle` | `PremiumObservation.payment_cycle` | premium_observation.schema.json | 선택 | 금지 | `monthly` |
| `plan_tab` | `PlanView.tab` | plan_view.schema.json | 필수 | 금지 | `current` |
| `statement_kind` | `NeedReason.statement_kind` | need_result.schema.json | 필수 | 금지 | `fact`, `unknown` |
| `statement_kind` | `PublicNeedReason.statement_kind` | public_need_result.schema.json | 필수 | 금지 | `fact`, `unknown`, `user_assumption` |
| `value_kind` | `AssertionValue.value_kind` | assertion.schema.json | 선택 | 금지 | `fixed` |

## 정본 근거와 미해결 항목

02는 `docs/blueprint/proposals/설계검토_결과/02_구현계약.md`다. 설명의 열거는 후보 근거이며 대기 필드는 문자열 형식만 제한한다. 결정 기록은 `docs/decisions/`에 있다.

| 축 | 근거 | 설명상의 후보 또는 승격 코드 | 판정 | 검토 사항 |
|---|---|---|---|---|
| `blocked_reason` | 02 §1.7, packages/twin-runtime/src/resolve.rs | `application_scope_unverified`, `applies_from_other_edition_unmodeled`, `competing_editions`, `cov_not_in_edition`, `edition_identity_unconfirmed`, `link_unapproved`, `multiple_candidates`, `no_rule`, `no_uses_edition`, `scope_unknown` | 승인 대기 | BlockReason의 코드와 공개·개인 시나리오 양쪽의 차단 사유를 함께 유지한다. |
| `chain_level` | 02 §2.4·§6.1, docs/BLUEPRINT.md §5.2 | `assertion`, `clause`, `criterion`, `edition`, `evaluation`, `premium`, `raw`, `rule`, `segment`, `source`, `viewmodel` | 승인 대기 | 02 §2.4의 열거에는 premium이 빠졌다. 가격 관측 단계의 포함 여부를 명시해야 한다. |
| `contract_effect` | DEC-CANON-AUDIT7-CONTRACT-EFFECT | `none`, `terminated_pay_reserve`, `void_refund_premium` | 승격 | kind에 맞는 효과 필드만 전송한다. |
| `contract_effect_kind` | DEC-CANON-AUDIT7-CONTRACT-EFFECT | `applies`, `none`, `undetermined` | 승격 | kind에 맞는 효과 필드만 전송한다. |
| `dependency_producer` | 02 §1.6 D1 | `compare`, `compose`, `engine_trace`, `need_assessment` | 승인 대기 | 결론을 만든 기능이 기록한다. compose가 출처를 추측하지 않는다. |
| `dependency_state` | 02 §1.6 D2–D5, §2.4 | `held`, `kept`, `partial` | 승인 대기 | partial은 제외 계약을 보존한다. 의존 미확인은 held로 유지한다. |
| `detail_layer` | 02 §2.4 CoverageDetail, R07 | `differences`, `limits_renewal`, `price`, `scenario`, `source`, `what_is_covered`, `when_not_paid` | 승인 대기 | 표시 순서와 layers[1]의 결론을 뒤집는 제외를 유지한다. |
| `judged_by` | 02 §2.4·C-08, packages/twin-runtime/src/input_stage.rs | — | 열린 목록 | 규칙의 네 판정 주체와 결과 예시 input_stage의 관계가 미확정이다. 자동 치환하지 않는다. |
| `line_kind` | 02 §2.4, common.schema.json ViewLine | — | 열린 목록 | 면책·감액·정의상 제외는 예시다. 행 종류의 전체 코드와 표시 문구가 필요하다. |
| `not_comparable_reason` | 02 §2.3·§2.4 CompareView, services/api/src/public/comparisons/mod.rs | — | 열린 목록 | 비교 거절 사유 목록이 열려 있다. API의 terms_missing 등 기존 코드의 의미와 범위를 먼저 확정한다. |
| `overlap_state` | 02 §1.6 D2–D5 | `ambiguous`, `conflicting`, `hold`, `input_missing`, `not_found` | 승인 대기 | 미확인 값과 영향 범위 미확인을 분리한다. 누락을 확정으로 간주하지 않는다. |
| `package_binding` | docs/data/PREMIUM_DATA_CONTRACT.md, DEC-O04, services/knowledge/premium/lib.rs | `none`, `requires_base_contract`, `requires_main`, `source_bundle` | 승인 대기 | 코드 none과 관측 누락은 다르다. source_bundle의 가격을 구성원에게 배분하지 않는다. |
| `payment_cycle` | docs/data/PREMIUM_DATA_CONTRACT.md, DEC-O04, packages/schemas/src/checks.rs | — | 열린 목록 | 주기 전체 목록이 열려 있다. annual_over_12는 연납의 파생 표시다. 월납 가격으로 쓰지 않는다. |
| `plan_tab` | docs/design/화면_조작_설계서.md §4.3 | `current`, `proposal` | 승인 대기 | 현재 유지와 보완안 탭의 기존 코드를 유지한다. |
| `statement_kind` | 02 §1.5·§2.4 NeedResult | `calc_result`, `criteria_eval`, `fact`, `unknown`, `user_assumption` | 승인 대기 | 사실·기준·가정·계산·미확인의 근거 요건을 공개·개인 양쪽에서 유지한다. |
| `value_kind` | 02 §1.2, docs/data/DATA_PIPELINE_CONTRACT.md §4 | `contract_selected`, `fixed`, `upper_bound` | 승인 대기 | 상한과 계약자가 선택하는 금액을 확정액으로 바꾸지 않는다. amount_form과 구분한다. |

## 생성자와 시험에서 추가로 확인한 코드

- `blocked_reason`의 BlockReason 선언은 `application_scope_unverified`, `applies_from_other_edition_unmodeled`, `competing_editions`, `cov_not_in_edition`, `edition_identity_unconfirmed`, `link_unapproved`, `multiple_candidates`, `no_rule`, `no_uses_edition`, `scope_unknown`다. 모든 코드가 실행되었다는 뜻은 아니다.
- `judged_by`의 JudgedBy 선언은 `contract_twin`, `ontology`, `parameter_table`, `time_stage`다. 모든 코드가 실행되었다는 뜻은 아니다.
- `services/scenario-api/src/lib.rs`는 판정 주체와 차단 사유를 as_str()로 전달한다.
- `services/knowledge/premium/lib.rs`의 묶음 비교 대상 코드는 `none`, `requires_base_contract`, `requires_main`, `source_bundle`다.
- `PremiumObservation.raw.fixture.json`의 payment_cycle과 package_binding은 생략됐고 missing_dimensions에 표시됐다. 원시 가격을 보존하며 비교 자격은 꺼진다.
- `packages/schemas/src/tests.rs`의 payment_cycle 전송 예는 annual, monthly다. 조건 하위 키와 최상위 누락 표시는 구별한다.

## 예시별 출처

- `AssertionValue.value_kind`의 `fixed`는 `Assertion.value.fixture.json`에 있다.
- `BlockedBy.reason`의 `edition_identity_unconfirmed`는 `ScenarioResult.blocked.fixture.json`에 있다.
- `ChainStep.level`의 `clause`는 `EvidenceView.fixture.json`에 있다.
- `ChainStep.level`의 `raw`는 `EvidenceView.fixture.json`에 있다.
- `ChainStep.level`의 `segment`는 `EvidenceView.fixture.json`에 있다.
- `ChainStep.level`의 `source`는 `EvidenceView.fixture.json`에 있다.
- `ConclusionDependency.produced_by`의 `need_assessment`는 `NeedResult.fixture.json`에 있다.
- `ContractEffectResult.conditional_effect`의 `terminated_pay_reserve`는 `EvaluationResult.undetermined.fixture.json`에 있다.
- `ContractEffectResult.effect`의 `void_refund_premium`는 `EvaluationResult.payable.fixture.json`에 있다.
- `ContractEffectResult.kind`의 `applies`는 `EvaluationResult.payable.fixture.json`에 있다.
- `ContractEffectResult.kind`의 `none`는 `PublicScenarioResult.evaluated.fixture.json`, `ScenarioResult.evaluated.fixture.json`, `ScenarioResult.zero_denominator.fixture.json`에 있다.
- `ContractEffectResult.kind`의 `undetermined`는 `EvaluationResult.undetermined.fixture.json`에 있다.
- `DependencyStatus.dependency_state`의 `held`는 `ScenarioResult.blocked.fixture.json`에 있다.
- `DependencyStatus.dependency_state`의 `kept`는 `ScenarioResult.evaluated.fixture.json`에 있다.
- `DetailLayer.layer`의 `what_is_covered`는 `CoverageDetail.fixture.json`에 있다.
- `DetailLayer.layer`의 `when_not_paid`는 `CoverageDetail.fixture.json`에 있다.
- `InputJudgement.judged_by`의 `input_stage`는 `ScenarioResult.evaluated.fixture.json`에 있다.
- `NeedReason.statement_kind`의 `fact`는 `NeedResult.fixture.json`, `PlanView.fixture.json`에 있다.
- `NeedReason.statement_kind`의 `unknown`는 `NeedResult.fixture.json`에 있다.
- `NotComparableReason.reason`의 `terms_missing`는 `CompareView.fixture.json`에 있다.
- `PlanView.tab`의 `current`는 `PlanView.fixture.json`에 있다.
- `PremiumObservation.package_binding`의 `source_bundle`는 `PremiumObservation.full.fixture.json`, `PremiumObservation.plan_high.fixture.json`, `PremiumObservation.plan_low.fixture.json`에 있다.
- `PremiumObservation.payment_cycle`의 `monthly`는 `PremiumObservation.full.fixture.json`, `PremiumObservation.plan_high.fixture.json`, `PremiumObservation.plan_low.fixture.json`에 있다.
- `PublicBlockedBy.reason`의 `edition_identity_unconfirmed`는 `PublicScenarioResult.blocked.fixture.json`에 있다.
- `PublicInputJudgement.judged_by`의 `input_stage`는 `PublicScenarioResult.evaluated.fixture.json`에 있다.
- `PublicNeedDependency.dependency_state`의 `held`는 `CoverageDetail.fixture.json`, `PublicNeedResult.fixture.json`에 있다.
- `PublicNeedReason.statement_kind`의 `fact`는 `PublicNeedResult.fixture.json`에 있다.
- `PublicNeedReason.statement_kind`의 `unknown`는 `PublicNeedResult.fixture.json`에 있다.
- `PublicNeedReason.statement_kind`의 `user_assumption`는 `PublicNeedResult.fixture.json`에 있다.
- `PublicUnknownOverlap.state`의 `input_missing`는 `PublicNeedResult.fixture.json`에 있다.
- `PublicUnknownOverlap.state`의 `not_found`는 `CoverageDetail.fixture.json`에 있다.
- `UnknownOverlap.state`의 `ambiguous`는 `ScenarioResult.blocked.fixture.json`에 있다.
- `UnknownOverlap.state`의 `input_missing`는 `NeedResult.fixture.json`에 있다.
- `ViewLine.kind`의 `waiting`는 `CoverageDetail.fixture.json`에 있다.

## 재현

저장소 루트에서 `python3 -I tools/task_tests/T-CT-09/audit.py`로 대조한다. `--write`는 이 조사표만 다시 쓴다. 실행 결과와 범위는 같은 디렉터리의 `offline.log`를 참조한다.
