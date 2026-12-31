-- Preserve historical observations while excluding unverified derivations from new comparisons.

CREATE FUNCTION public.premium_evidence_ref_semantic(ref text)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog AS $fn$
DECLARE
    seg_from numeric;
    seg_to numeric;
    page numeric;
    bbox text;
    coord text;
    i int;
BEGIN
    IF ref IS NULL THEN RETURN false; END IF;
    IF ref LIKE 'clause:%' THEN
        seg_from := substring(ref from ':p([0-9]+)-[0-9]+:')::numeric;
        seg_to := substring(ref from ':p[0-9]+-([0-9]+):')::numeric;
        page := substring(ref from '#p([0-9]+):')::numeric;
        IF seg_from IS NULL OR seg_to IS NULL OR page IS NULL
           OR page < seg_from OR page > seg_to THEN
            RETURN false;
        END IF;
        bbox := substring(ref from '@([0-9.]+,[0-9.]+,[0-9.]+,[0-9.]+)$');
        IF bbox IS NOT NULL THEN
            FOR i IN 1..4 LOOP
                coord := split_part(bbox, ',', i);
                IF coord !~ '^([0-9]+(\.[0-9]*)?|\.[0-9]+)$' THEN
                    RETURN false;
                END IF;
            END LOOP;
            IF split_part(bbox, ',', 3)::numeric <= 0
               OR split_part(bbox, ',', 4)::numeric <= 0 THEN
                RETURN false;
            END IF;
        END IF;
    END IF;
    RETURN true;
END $fn$;
REVOKE ALL ON FUNCTION public.premium_evidence_ref_semantic(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.premium_evidence_ref_semantic(text)
    TO data_writer, knowledge_writer, personal;

CREATE FUNCTION public.premium_derivation_valid(k text, d jsonb, amount bigint, basis text)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog AS $$
DECLARE
    item jsonb;
    total numeric := 0;
    divisor numeric;
    unit numeric := 1;
    units numeric;
    rem numeric;
    mode text;
    ref_pattern constant text := '^(?:seg:[0-9a-f]{12,64}:p[0-9]+-[0-9]+:[a-z][a-z0-9_]*:[A-Za-z0-9._-]+|clause:seg:[0-9a-f]{12,64}:p[0-9]+-[0-9]+:[a-z][a-z0-9_]*:[A-Za-z0-9._-]+/[^\s#]+#p[0-9]+:[A-Za-z0-9._-]+@[A-Za-z0-9._-]+(@[0-9.]+,[0-9.]+,[0-9.]+,[0-9.]+)?|ted:[0-9A-HJKMNP-TV-Z]{26}|premium:[0-9A-HJKMNP-TV-Z]{26}|assertion:[0-9A-HJKMNP-TV-Z]{26}|rule:[A-Za-z0-9._-]+@[A-Za-z0-9._-]+#[0-9a-f]{12}|obs:src:[^\s]+/[0-9]{4}-[0-9]{2}-[0-9]{2}T[^\s/]+/[0-9a-f]{16}|raw:sha256:[0-9a-f]{64}|eval:[0-9A-HJKMNP-TV-Z]{26}|crit:[a-z0-9_-]+@[0-9]+)$';
BEGIN
    IF k = 'none' THEN RETURN d IS NULL; END IF;
    IF (jsonb_typeof(d) = 'object' AND d->>'kind' = k
        AND jsonb_typeof(d->'inputs') = 'array'
        AND jsonb_typeof(d->'result_krw') = 'number'
        AND d->>'result_krw' = amount::text AND amount BETWEEN 0 AND 9007199254740991) IS NOT TRUE
    THEN RETURN false; END IF;
    IF jsonb_array_length(d->'inputs') = 0 THEN RETURN false; END IF;
    FOR item IN SELECT value FROM jsonb_array_elements(d->'inputs') LOOP
        IF (jsonb_typeof(item->'amount_krw') = 'number'
            AND item->>'amount_krw' ~ '^[0-9]+$'
            AND jsonb_typeof(item->'evidence_ref') = 'string'
            AND item->>'evidence_ref' ~ ref_pattern
            AND public.premium_evidence_ref_semantic(item->>'evidence_ref')) IS NOT TRUE
        THEN RETURN false; END IF;
        IF (item->>'amount_krw')::numeric > 9007199254740991 THEN RETURN false; END IF;
        total := total + (item->>'amount_krw')::numeric;
    END LOOP;
    IF (basis = 'table_derived' OR d ? 'rate_artifact_ref')
       AND ((d->>'rate_artifact_ref') ~ ref_pattern
            AND public.premium_evidence_ref_semantic(d->>'rate_artifact_ref')) IS NOT TRUE THEN RETURN false; END IF;
    IF (basis = 'table_derived' OR d ? 'reproduction_record_ref')
       AND ((d->>'reproduction_record_ref') ~ ref_pattern
            AND public.premium_evidence_ref_semantic(d->>'reproduction_record_ref')) IS NOT TRUE THEN RETURN false; END IF;
    IF k <> 'rate_table_reproduction' OR d ? 'count' THEN
        IF (jsonb_typeof(d->'count') = 'number' AND d->>'count' ~ '^[0-9]+$') IS NOT TRUE
        THEN RETURN false; END IF;
        divisor := (d->>'count')::numeric;
        IF divisor NOT BETWEEN 2 AND 9223372036854775807
            OR (k = 'annual_over_12' AND divisor <> 12) THEN RETURN false; END IF;
    END IF;
    IF d ? 'rounding' THEN
        IF (jsonb_typeof(d#>'{rounding,unit_krw}') = 'number'
            AND d#>>'{rounding,unit_krw}' ~ '^[1-9][0-9]*$'
            AND d#>>'{rounding,mode}' IN ('floor','ceil','half_up','half_even')) IS NOT TRUE
        THEN RETURN false; END IF;
        mode := d#>>'{rounding,mode}';
        unit := (d#>>'{rounding,unit_krw}')::numeric;
    END IF;
    IF unit > 9223372036854775807 THEN RETURN false; END IF;
    IF k = 'rate_table_reproduction' THEN RETURN basis = 'table_derived'; END IF;
    IF total > 9223372036854775807 THEN RETURN false; END IF;
    divisor := divisor * unit;
    IF divisor > 9223372036854775807 THEN RETURN false; END IF;
    units := div(total, divisor);
    rem := mod(total, divisor);
    IF mode IS NULL AND rem <> 0 THEN RETURN false; END IF;
    IF (mode = 'ceil' AND rem <> 0) OR (mode = 'half_up' AND rem * 2 >= divisor)
       OR (mode = 'half_even' AND (rem * 2 > divisor OR (rem * 2 = divisor AND mod(units,2) = 1)))
    THEN units := units + 1; END IF;
    RETURN units * unit = amount;
END $$;
REVOKE ALL ON FUNCTION public.premium_derivation_valid(text,jsonb,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.premium_derivation_valid(text,jsonb,bigint,text)
    TO data_writer, knowledge_writer, personal;

ALTER TABLE public.premium_observation
    ADD CONSTRAINT chk_premium_structured_derivation CHECK (
        public.premium_derivation_valid(derivation_kind, derivation, raw_amount, price_basis) IS TRUE
    ) NOT VALID,
    ADD CONSTRAINT chk_premium_valid_cycle CHECK (
        NOT comparison_eligible OR public.premium_condition_values_known(jsonb_build_object('cycle',payment_cycle))
    ) NOT VALID;

CREATE OR REPLACE VIEW public.premium_comparison_candidates WITH (security_invoker = true) AS
SELECT p.* FROM public.premium_observation p
JOIN public.premium_comparison_basis b ON b.id = p.comparison_basis_id
WHERE p.comparison_eligible AND p.source_revision IS NOT NULL
  AND p.conditions ?& b.required_condition_dimensions
  AND public.premium_condition_values_known(p.conditions)
  AND public.premium_condition_values_known(jsonb_build_object('cycle',p.payment_cycle))
  AND public.premium_derivation_valid(p.derivation_kind, p.derivation, p.raw_amount, p.price_basis);

-- Pre-08 raw rows may also lack the gap markers required on new inserts.
-- Keep these in the content view for replay. Do not silently promote them.
CREATE VIEW public.premium_candidate_members WITH (security_invoker = true) AS
SELECT * FROM public.premium_comparison_candidates
UNION ALL
SELECT p.* FROM public.premium_observation p
WHERE NOT p.comparison_eligible
  AND public.premium_condition_gaps_valid(p.conditions, p.missing_dimensions)
  AND (p.payment_cycle IS NULL) = ('payment_cycle' = ANY (p.missing_dimensions))
  AND (p.comparison_basis_id IS NULL) = ('comparison_basis_id' = ANY (p.missing_dimensions))
  AND (p.package_binding IS NULL OR 'components' = ANY (p.missing_dimensions)
       OR public.premium_components_complete(p.components,p.package_binding,p.coverage_ref))
  AND public.premium_derivation_valid(p.derivation_kind, p.derivation, p.raw_amount, p.price_basis);
GRANT SELECT ON public.premium_candidate_members TO data_writer, knowledge_writer;
