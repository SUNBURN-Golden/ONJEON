-- 파생 가격의 계산 근거(derivation_kind·derivation)를 추가한다.
-- 근거: docs/decisions/audit9-premium-derived-prices.md, packages/schemas/json/premium_observation.schema.json.
-- price_basis는 근거 유형으로 두고, 계산 변환은 별도 축·구조로 기록한다.
-- 어휘 값은 packages/schemas/vocabulary.json이 정본이며 tests/test_vocab_sync.py가 대조한다.

CREATE DOMAIN vocab_derivation_kind AS text CHECK (VALUE IN (
    'none', 'rate_table_reproduction', 'period_total_over_count', 'annual_over_12'
));

ALTER TABLE public.premium_observation
    ADD COLUMN derivation_kind vocab_derivation_kind NOT NULL DEFAULT 'none',
    ADD COLUMN derivation jsonb,
    -- value_state=derived일 때만 파생 방식과 구조가 있고, 그 외에는 없다.
    ADD CONSTRAINT chk_premium_derivation_kind CHECK (
        (value_state = 'derived') = (derivation_kind <> 'none')
    ),
    -- 구조화된 계산만 허용한다(free-text derivation 금지). result_krw는 저장 금액과 같아야 한다.
    ADD CONSTRAINT chk_premium_derivation CHECK (
        (derivation_kind = 'none' AND derivation IS NULL)
        OR (
            value_state = 'derived'
            AND derivation IS NOT NULL
            AND jsonb_typeof(derivation) = 'object'
            AND derivation ->> 'kind' = derivation_kind
            AND CASE
                    WHEN derivation ->> 'result_krw' ~ '^[0-9]+$'
                    THEN (derivation ->> 'result_krw')::bigint = raw_amount
                    ELSE false
                END
        )
    ),
    -- 연납÷12는 월납이 아니므로 월 단위 비교 자격을 주지 않는다.
    ADD CONSTRAINT chk_premium_annual_not_monthly_comparable CHECK (
        derivation_kind <> 'annual_over_12' OR NOT comparison_eligible
    ),
    -- 요율표 재현은 요율·산식 산출물과 재현 기록이 모두 있어야 한다.
    ADD CONSTRAINT chk_premium_rate_table_artifacts CHECK (
        derivation_kind <> 'rate_table_reproduction'
        OR (derivation ? 'rate_artifact_ref' AND derivation ? 'reproduction_record_ref')
    );
