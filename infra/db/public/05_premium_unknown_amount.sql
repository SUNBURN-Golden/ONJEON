-- 금액을 읽지 못한 상태(value_state가 observed/derived가 아님)를 숫자로 저장하지 않는다(I1·I7).
-- 근거: docs/decisions/, packages/schemas/json/premium_observation.schema.json,
--       packages/schemas/src/checks.rs의 chk_premium_amount_matches_value_state.
-- 이 파일은 01~04를 적용한 DB와 새 설치(apply.sh) 모두에 적용한다. 01_schema.sql은 고치지 않는다.

ALTER TABLE public.premium_observation
    ADD COLUMN unknown_reason text;                                      -- 금액을 알 수 없는 이유. observed/derived이면 NULL

-- 기존 스키마는 raw_amount를 NOT NULL로 두었으므로 금액을 모르는 관측도 숫자를 요구했다.
-- append_only 표라 정정 행을 추가해도 기존 행은 남는다. 업그레이드가 그 행 때문에 영구히
-- 막히지 않도록, 이 마이그레이션 안에서만 append_only 트리거를 끄고 금액을 모르는 행의
-- 숫자를 NULL로 바꾸며 이유가 없으면 이전 사유를 남긴다. 행 id는 유지한다.

ALTER TABLE public.premium_observation
    ALTER COLUMN raw_amount DROP NOT NULL;

ALTER TABLE public.premium_observation DISABLE TRIGGER append_only;
UPDATE public.premium_observation
   SET raw_amount = NULL,
       unknown_reason = COALESCE(CASE WHEN unknown_reason ~ '[^[:space:]]' THEN unknown_reason END, 'migrated: amount unknown before 05')
 WHERE value_state NOT IN ('observed', 'derived');
ALTER TABLE public.premium_observation ENABLE TRIGGER append_only;

ALTER TABLE public.premium_observation
    -- I1: 금액을 모르는 상태는 숫자(0원 포함)로 저장하지 않고 NULL로 남긴다. 알려진 상태는 금액이 있어야 한다.
    ADD CONSTRAINT chk_premium_amount_matches_value_state CHECK (
        (value_state IN ('observed', 'derived')) = (raw_amount IS NOT NULL)
    ),
    -- 금액이 없으면 공백이 아닌 이유가 있어야 하고, 알려진 금액에는 이유를 붙이지 않는다.
    ADD CONSTRAINT chk_premium_unknown_reason_matches_value_state CHECK (
        CASE
            WHEN value_state IN ('observed', 'derived') THEN unknown_reason IS NULL
            ELSE unknown_reason IS NOT NULL AND unknown_reason ~ '[^[:space:]]'
        END
    );
