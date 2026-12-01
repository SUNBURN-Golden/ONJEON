-- A price names the coverage occurrences actually included in its source amount.
-- A raw observation may know only some of them or omit their insured amounts.
CREATE FUNCTION public.premium_components_complete(components jsonb, binding text)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT CASE WHEN jsonb_typeof(components) = 'array' THEN (
        SELECT count(*) >= CASE WHEN binding = 'source_bundle' THEN 2 ELSE 1 END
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
REVOKE ALL ON FUNCTION public.premium_components_complete(jsonb, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.premium_components_complete(jsonb, text) TO data_writer, knowledge_writer;

-- Under the migration transaction's exclusive table lock, retain the old
-- qualification for historical replay and correct only current eligibility/gaps.
ALTER TABLE public.premium_observation
    ADD COLUMN components jsonb,
    ADD COLUMN qualification_v4 jsonb,
    DISABLE TRIGGER append_only;

UPDATE public.premium_observation
SET qualification_v4 = jsonb_build_object('comparison_eligible', comparison_eligible,
                                          'missing_dimensions', missing_dimensions),
    comparison_eligible = false,
    missing_dimensions = array_append(missing_dimensions, 'components')
WHERE package_binding IS NOT NULL AND NOT ('components' = ANY (missing_dimensions));

ALTER TABLE public.premium_observation
    ENABLE TRIGGER append_only,
    ADD CONSTRAINT chk_premium_missing_components CHECK (
        package_binding IS NULL OR public.premium_components_complete(components, package_binding)
        OR 'components' = ANY (missing_dimensions)
    ),
    DROP CONSTRAINT chk_premium_raw_vs_eligible,
    ADD CONSTRAINT chk_premium_raw_vs_eligible CHECK (
        NOT comparison_eligible OR (
            coalesce(conditions, '{}'::jsonb) <> '{}'::jsonb
            AND NOT (conditions @? '$.keyvalue() ? (@.key like_regex "^[[:space:]]*$" || @.value.type() != "string" || @.value like_regex "^[[:space:]]*$")')
            AND value_state IN ('observed', 'derived')
            AND price_basis IN ('illustrative', 'table_derived')
            AND package_binding IS NOT NULL
            AND package_binding IN ('none', 'requires_main', 'requires_base_contract', 'source_bundle')
            AND public.premium_components_complete(components, package_binding)
            AND source_as_of IS NOT NULL AND comparison_basis_id IS NOT NULL AND payment_cycle IS NOT NULL
            AND cardinality(missing_dimensions) = 0 AND review_status = 'accepted'
        )
    );

-- Only the migration populated the prior qualification of historical rows.
CREATE TRIGGER premium_qualification_v4_read_only BEFORE INSERT ON public.premium_observation
    FOR EACH ROW WHEN (NEW.qualification_v4 IS NOT NULL) EXECUTE FUNCTION public.forbid_mutation();
