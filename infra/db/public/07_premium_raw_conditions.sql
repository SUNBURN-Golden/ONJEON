-- 06까지의 행에는 모두 조건이 있다. 원시 관측은 다시 쓰지 않는다.
ALTER TABLE public.premium_observation
    DROP CONSTRAINT premium_observation_raw_amount_check,
    ADD CONSTRAINT chk_premium_raw_amount CHECK (
        raw_amount IS NULL OR raw_amount >= 0
    ),
    DROP CONSTRAINT chk_premium_missing_as_of,
    ADD CONSTRAINT chk_premium_missing_as_of CHECK (
        (source_as_of IS NULL) = (missing_dimensions && ARRAY['as_of', 'source_as_of'])
    ) NOT VALID,
    -- Keep the historical name for the knowledge 001 extension, which
    -- replaces this check with its stronger raw-only check after LIKE.
    DROP CONSTRAINT chk_premium_conditions_required,
    ADD CONSTRAINT chk_premium_conditions_required CHECK (
        coalesce(conditions, '{}'::jsonb) <> '{}'::jsonb
        OR 'conditions' = ANY (missing_dimensions)
    );
-- 일부 조건만 확인했으면 누락 차원을 함께 기록할 수 있다.
-- chk_premium_raw_vs_eligible은 조건·구성·기준일, 빈 공백 목록과 accepted 결정을 요구한다.

-- Canonical member content for freezing and replaying premium observations.
CREATE FUNCTION public.premium_observation_snapshot(p public.premium_observation)
RETURNS jsonb LANGUAGE sql STABLE SET search_path = pg_catalog SET TimeZone = 'UTC' AS $$
    SELECT to_jsonb(p);
$$;

CREATE VIEW public.premium_observation_content WITH (security_invoker = true) AS
SELECT p.id, public.premium_observation_snapshot(p) AS content
FROM public.premium_observation p;

REVOKE ALL ON FUNCTION public.premium_observation_snapshot(public.premium_observation) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.premium_observation_snapshot(public.premium_observation) TO data_writer, knowledge_writer, personal;
GRANT SELECT ON public.premium_observation_content TO data_writer, knowledge_writer, personal;
