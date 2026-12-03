-- A price names the coverage occurrences actually included in its source amount.
-- A raw observation may know only some of them or omit their insured amounts.
CREATE FUNCTION public.premium_components_complete(components jsonb, binding text, coverage_ref text)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT CASE WHEN jsonb_typeof(components) = 'array' THEN (
        SELECT count(*) >= CASE WHEN binding = 'source_bundle' THEN 2 ELSE 1 END
           AND (coverage_ref IS NULL OR (count(*) = 1 AND min(item->>'cov_ref') = coverage_ref))
           AND count(DISTINCT item->>'cov_ref') = count(*)
           AND bool_and(coalesce(
               (item->>'cov_ref') ~ '^cov:ted:[0-9A-HJKMNP-TV-Z]{26}/[^[:space:]]+$'
               AND CASE WHEN jsonb_typeof(item->'insured_amount_krw') = 'number' THEN
                   (item->>'insured_amount_krw') ~ '^(0|[1-9][0-9]*)$'
                   AND (item->>'insured_amount_krw')::numeric <= 9223372036854775807
               ELSE false END, false))
        FROM jsonb_array_elements(components) AS c(item)
    ) ELSE false END;
$$;
REVOKE ALL ON FUNCTION public.premium_components_complete(jsonb, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.premium_components_complete(jsonb, text, text) TO data_writer, knowledge_writer;

-- Legacy rows keep their original qualification and gap list for release replay.
-- NOT VALID enforces the stronger checks on every new insert without backfilling immutable rows.
ALTER TABLE public.premium_observation
    ADD COLUMN components jsonb,
    ADD COLUMN product_ref text,
    ADD COLUMN sales_config_ref text,
    ADD COLUMN coverage_ref text,
    ADD COLUMN source_revision text,
    ADD COLUMN effective_from date,
    ADD COLUMN effective_to date,
    ADD COLUMN effective_open_ended boolean,
    ADD CONSTRAINT chk_premium_priced_subject CHECK (
        (product_ref IS NULL OR product_ref ~ '^[^[:space:]]+$')
        AND (sales_config_ref IS NULL OR sales_config_ref ~ '^sc:[0-9A-HJKMNP-TV-Z]{26}$')
        AND (coverage_ref IS NULL OR coverage_ref ~ '^cov:ted:[0-9A-HJKMNP-TV-Z]{26}/[^[:space:]]+$')
    ),
    ADD CONSTRAINT chk_premium_source_revision CHECK (
        source_revision IS NULL OR source_revision ~ '^raw:sha256:[0-9a-f]{64}$'
    ),
    ADD CONSTRAINT chk_premium_effective_period CHECK (
        (effective_from IS NULL OR effective_from BETWEEN DATE '0001-01-01' AND DATE '9999-12-31')
        AND (effective_to IS NULL OR effective_to BETWEEN DATE '0001-01-01' AND DATE '9999-12-31')
        AND (effective_from <= effective_to OR effective_from IS NULL OR effective_to IS NULL)
        AND (effective_open_ended IS NOT TRUE OR effective_to IS NULL)
    ),
    DROP CONSTRAINT chk_premium_missing_conditions,
    ADD CONSTRAINT chk_premium_missing_conditions CHECK (
        'conditions' = ANY (missing_dimensions) OR (
            coalesce(conditions, '{}'::jsonb) <> '{}'::jsonb
            AND NOT (conditions @? '$.keyvalue() ? (@.key like_regex "^[[:space:]]*$" || @.value.type() != "string" || @.value like_regex "^[[:space:]]*$")')
        )
    ) NOT VALID,
    ADD CONSTRAINT chk_premium_missing_components CHECK (
        package_binding IS NULL OR public.premium_components_complete(components, package_binding, coverage_ref)
        OR 'components' = ANY (missing_dimensions)
    ) NOT VALID,
    DROP CONSTRAINT chk_premium_raw_vs_eligible,
    ADD CONSTRAINT chk_premium_raw_vs_eligible CHECK (
        NOT comparison_eligible OR (
            value_state IN ('observed', 'derived')
            AND price_basis IN ('illustrative', 'table_derived')
            AND package_binding IS NOT NULL
            AND package_binding IN ('none', 'requires_main', 'requires_base_contract', 'source_bundle')
            AND public.premium_components_complete(components, package_binding, coverage_ref)
            AND product_ref IS NOT NULL AND sales_config_ref IS NOT NULL AND source_revision IS NOT NULL
            AND source_as_of BETWEEN DATE '0001-01-01' AND DATE '9999-12-31'
            AND source_as_of IS NOT NULL AND effective_from IS NOT NULL AND effective_from <= source_as_of
            AND (effective_open_ended IS TRUE OR (effective_to IS NOT NULL AND source_as_of <= effective_to))
            AND comparison_basis_id IS NOT NULL AND payment_cycle IS NOT NULL
            AND cardinality(missing_dimensions) = 0 AND review_status = 'accepted'
        )
    ) NOT VALID;

-- An absent 05 field contributes no key to canonical content. Preserve legacy
-- fields (including their nulls) and values inside raw conditions and components.
CREATE OR REPLACE FUNCTION public.premium_observation_snapshot(p public.premium_observation)
RETURNS jsonb LANGUAGE sql STABLE SET search_path = pg_catalog SET TimeZone = 'UTC' AS $$
    SELECT jsonb_object_agg(key, value)
    FROM jsonb_each(to_jsonb(p))
    WHERE value <> 'null'::jsonb OR key NOT IN (
        'components', 'product_ref', 'sales_config_ref', 'coverage_ref',
        'source_revision', 'effective_from', 'effective_to', 'effective_open_ended'
    );
$$;

CREATE OR REPLACE VIEW public.premium_observation_content WITH (security_invoker = true) AS
SELECT p.id, public.premium_observation_snapshot(p) AS content
FROM public.premium_observation p;

REVOKE ALL ON FUNCTION public.premium_observation_snapshot(public.premium_observation) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.premium_observation_snapshot(public.premium_observation) TO data_writer, knowledge_writer, personal;
GRANT SELECT ON public.premium_observation_content TO data_writer, knowledge_writer, personal;

-- Every 05 eligible insert has a source revision. Rows written through 04
-- lack one, regardless of the eligibility flag recorded in their frozen content.
CREATE VIEW public.premium_comparison_candidates WITH (security_invoker = true) AS
SELECT p.* FROM public.premium_observation p
WHERE p.comparison_eligible AND p.source_revision IS NOT NULL;

GRANT SELECT ON public.premium_comparison_candidates TO data_writer, knowledge_writer, personal;
