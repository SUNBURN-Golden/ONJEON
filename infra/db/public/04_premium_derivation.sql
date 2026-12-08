-- 파생 가격의 계산 근거(derivation_kind·derivation)를 추가한다.
-- 근거: docs/decisions/audit9-premium-derived-prices.md, packages/schemas/json/premium_observation.schema.json.
-- price_basis는 근거 유형으로 두고, 계산 변환은 별도 축·구조로 기록한다.
-- 어휘 값은 packages/schemas/vocabulary.json이 정본이며 tests/test_vocab_sync.py가 대조한다.

CREATE DOMAIN vocab_derivation_kind AS text CHECK (VALUE IN (
    'none', 'rate_table_reproduction', 'period_total_over_count', 'annual_over_12'
));

ALTER TABLE public.premium_observation
    ADD COLUMN derivation_kind vocab_derivation_kind NOT NULL DEFAULT 'none',
    ADD COLUMN derivation jsonb;

-- 업그레이드 안전장치: 기존 스키마에서는 value_state='derived'인 행에 계산 근거가 없을 수 있다.
-- 그런 행은 아래 제약을 만족할 수 없으므로 ALTER가 중간에 실패하는 대신 먼저 무엇을 고쳐야 하는지 알린다.
DO $$
DECLARE unstructured bigint;
BEGIN
    SELECT count(*) INTO unstructured
      FROM public.premium_observation
     WHERE value_state = 'derived' AND derivation IS NULL;
    IF unstructured > 0 THEN
        RAISE EXCEPTION '04_premium_derivation: % existing derived premium_observation row(s) have no structured derivation_kind/derivation; backfill them or change their value_state before upgrading', unstructured
          USING ERRCODE = '23514', CONSTRAINT = 'chk_premium_derivation_kind';
    END IF;
END $$;

ALTER TABLE public.premium_observation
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
    -- table_derived는 재현된 금액의 근거 유형이다. 관측 금액에 붙일 수 없고, 요율표 재현
    -- 또는 요율표로 재현한 연납 금액을 12로 나눈 경우에만 쓴다(결정 문서).
    ADD CONSTRAINT chk_premium_table_derived_requires_derivation CHECK (
        price_basis <> 'table_derived'
        OR (value_state = 'derived' AND derivation_kind IN ('rate_table_reproduction', 'annual_over_12'))
    ),
    -- 연납÷12는 연납 관측에서만 만든다. 월납/미상 주기를 연납÷12로 표시하면 실제 월납과 구별되지 않는다.
    -- payment_cycle은 NULL일 수 있으므로 `= 'annual'`은 NULL에서 통과(NULL)해 버린다. IS NOT DISTINCT FROM으로 닫는다.
    ADD CONSTRAINT chk_premium_annual_requires_annual_cycle CHECK (
        derivation_kind <> 'annual_over_12' OR payment_cycle IS NOT DISTINCT FROM 'annual'
    ),
    -- 요율표 재현(table_derived)은 요율·산식 산출물과 재현 기록이 모두 있어야 한다.
    -- `?`는 JSON null에도 참이고 빈 문자열도 통과하므로 타입과 비어 있지 않음을 검사한다.
    -- 파생 행에만 적용해, 관측 금액의 table_derived 오용은 위 제약 하나로 거부되게 한다.
    ADD CONSTRAINT chk_premium_rate_table_artifacts CHECK (
        NOT (
            value_state = 'derived'
            AND (derivation_kind = 'rate_table_reproduction' OR price_basis = 'table_derived')
        )
        OR (
            derivation IS NOT NULL
            AND coalesce(jsonb_typeof(derivation -> 'rate_artifact_ref'), '') = 'string'
            AND coalesce(btrim(derivation ->> 'rate_artifact_ref'), '') <> ''
            AND coalesce(jsonb_typeof(derivation -> 'reproduction_record_ref'), '') = 'string'
            AND coalesce(btrim(derivation ->> 'reproduction_record_ref'), '') <> ''
        )
    );
