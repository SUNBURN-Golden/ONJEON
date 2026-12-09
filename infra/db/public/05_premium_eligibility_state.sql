-- 비교 자격(comparison_eligible)은 금액 상태와 납입주기·비교 기준까지 확인해야 한다.
-- 근거: docs/decisions/audit10-premium-eligibility-check.md, BLUEPRINT I8,
--       docs/data/PREMIUM_DATA_CONTRACT.md의 비교·계산 규칙 3,
--       packages/schemas/src/checks.rs의 chk_premium_raw_vs_eligible.
-- 이 파일은 01~04를 적용한 DB와 새 설치(apply.sh) 모두에 적용한다. 01_schema.sql은 고치지 않는다.

-- 기존 스키마의 chk_premium_raw_vs_eligible은 조건·구성·기준일·accepted만 보았다.
-- 그래서 모순(conflicting) 금액이나 납입주기·비교 기준이 없는 관측도 비교 자격을 얻을 수 있었다.
-- ALTER가 모호한 오류로 실패하는 대신, 먼저 손봐야 할 행의 수와 조건을 알린다
-- (04_premium_derivation.sql의 선검사와 같은 방식). append_only 표라 기존 행은 UPDATE할 수
-- 없으므로, 업그레이드 전에 정정 행을 새로 넣거나 comparison_eligible=false로 내려야 한다.
DO $$
DECLARE ineligible bigint;
BEGIN
    SELECT count(*) INTO ineligible
      FROM public.premium_observation
     WHERE comparison_eligible
       AND (value_state NOT IN ('observed', 'derived')
            OR payment_cycle IS NULL
            OR comparison_basis_id IS NULL);
    IF ineligible > 0 THEN
        RAISE EXCEPTION '05_premium_eligibility_state: % existing comparison_eligible row(s) lack value_state=observed|derived, payment_cycle or comparison_basis_id; correct or demote them before upgrading', ineligible
          USING ERRCODE = '23514', CONSTRAINT = 'chk_premium_raw_vs_eligible';
    END IF;
END $$;

ALTER TABLE public.premium_observation
    DROP CONSTRAINT chk_premium_raw_vs_eligible;

ALTER TABLE public.premium_observation
    -- I8·K13: 비교 자격은 조건·특약 구성·기준일이 모두 있고 근거(NOT NULL)가 있으며 accepted이고,
    -- 비교 가능한 금액 상태(observed/derived)와 납입주기·비교 기준이 있을 때만 true다.
    -- payment_cycle과 comparison_basis_id의 열 CHECK가 비어 있지 않은 형식을 이미 강제하므로
    -- 여기서는 NULL 여부를 닫는다.
    ADD CONSTRAINT chk_premium_raw_vs_eligible CHECK (
        NOT comparison_eligible
        OR (coalesce(conditions, '{}'::jsonb) <> '{}'::jsonb
            AND package_binding IS NOT NULL
            AND source_as_of IS NOT NULL
            AND cardinality(missing_dimensions) = 0
            AND review_status = 'accepted'
            AND value_state IN ('observed', 'derived')
            AND payment_cycle IS NOT NULL
            AND comparison_basis_id IS NOT NULL)
    );
