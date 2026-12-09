-- 금액을 읽지 못한 상태(value_state가 observed/derived가 아님)를 숫자로 저장하지 않는다(I1·I7).
-- 근거: docs/decisions/, packages/schemas/json/premium_observation.schema.json,
--       packages/schemas/src/checks.rs의 chk_premium_amount_matches_value_state.
-- 이 파일은 01~04를 적용한 DB와 새 설치(apply.sh) 모두에 적용한다. 01_schema.sql은 고치지 않는다.

ALTER TABLE public.premium_observation
    ADD COLUMN unknown_reason text;                                      -- 금액을 알 수 없는 이유. observed/derived이면 NULL

-- 기존 스키마는 raw_amount를 NOT NULL로 두었으므로 금액을 모르는 관측도 숫자를 요구했다.
-- 새 제약은 그런 행을 허용하지 않는다. ALTER가 모호한 오류로 중간에 실패하는 대신,
-- 먼저 손봐야 할 행의 수와 조건을 알린다(04_premium_derivation.sql의 선검사와 같은 방식).
-- append_only 표라 기존 행을 UPDATE할 수 없으므로, 업그레이드 전에 정정 행을 새로 넣거나
-- 별도 절차로 데이터를 옮긴 뒤 적용한다.
DO $$
DECLARE unknown_state_rows bigint;
BEGIN
    SELECT count(*) INTO unknown_state_rows
      FROM public.premium_observation
     WHERE value_state NOT IN ('observed', 'derived');
    IF unknown_state_rows > 0 THEN
        RAISE EXCEPTION '05_premium_unknown_amount: % existing premium_observation row(s) have value_state outside (observed, derived); they cannot keep a numeric raw_amount. Re-create them with raw_amount NULL and a non-empty unknown_reason (or correct their value_state) before upgrading', unknown_state_rows
          USING ERRCODE = '23514', CONSTRAINT = 'chk_premium_amount_matches_value_state';
    END IF;
END $$;

ALTER TABLE public.premium_observation
    ALTER COLUMN raw_amount DROP NOT NULL;

ALTER TABLE public.premium_observation
    -- I1: 금액을 모르는 상태는 숫자(0원 포함)로 저장하지 않고 NULL로 남긴다. 알려진 상태는 금액이 있어야 한다.
    ADD CONSTRAINT chk_premium_amount_matches_value_state CHECK (
        (value_state IN ('observed', 'derived')) = (raw_amount IS NOT NULL)
    ),
    -- 금액이 없으면 공백이 아닌 이유가 있어야 하고, 알려진 금액에는 이유를 붙이지 않는다.
    ADD CONSTRAINT chk_premium_unknown_reason_matches_value_state CHECK (
        CASE
            WHEN value_state IN ('observed', 'derived') THEN unknown_reason IS NULL
            ELSE unknown_reason IS NOT NULL AND btrim(unknown_reason) <> ''
        END
    );
