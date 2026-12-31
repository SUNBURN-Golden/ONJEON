-- Register each immutable label-dictionary condition set under its own basis ID.
CREATE FUNCTION public.premium_basis_dimensions_valid(dimensions text[])
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT array_ndims(dimensions) = 1 AND cardinality(dimensions) > 0
       AND count(DISTINCT name) = cardinality(dimensions)
       AND bool_and(name !~ '^[[:space:]]*$')
    FROM unnest(dimensions) AS d(name);
$$;

CREATE TABLE public.premium_comparison_basis (
    id text PRIMARY KEY CHECK (id ~ '^[^[:space:]]+$'),
    required_condition_dimensions text[] NOT NULL
        CHECK (public.premium_basis_dimensions_valid(required_condition_dimensions))
);
CREATE TRIGGER chk_no_private_ids BEFORE INSERT OR UPDATE ON public.premium_comparison_basis
    FOR EACH ROW EXECUTE FUNCTION public.chk_no_private_ids();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON public.premium_comparison_basis
    FOR EACH ROW EXECUTE FUNCTION public.forbid_mutation();
CREATE TRIGGER append_only_truncate BEFORE TRUNCATE ON public.premium_comparison_basis
    FOR EACH STATEMENT EXECUTE FUNCTION public.forbid_mutation();

-- The wire contract preserves partial conditions as strings. Missing status
-- markers are gaps, while an explicit not_applicable is a known value.
CREATE FUNCTION public.premium_condition_values_known(conditions jsonb)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT CASE WHEN jsonb_typeof(conditions) = 'object' THEN
        conditions <> '{}'::jsonb AND NOT EXISTS (
            SELECT 1 FROM jsonb_each(conditions) AS c(name, value)
            WHERE name ~ '^[[:space:]]*$'
               OR jsonb_typeof(value) <> 'string'
               OR lower(regexp_replace(value #>> '{}', '^[[:space:]]+|[[:space:]]+$', '', 'g') COLLATE "C")
                   IN ('', 'unknown', 'not_found', 'unreadable', 'conflicting', 'not_disclosed')
        )
    ELSE false END;
$$;

-- Bare fixed names refer to the observation. Only strip conditions. once.
CREATE FUNCTION public.premium_condition_marked(name text, missing text[])
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT ('conditions.' || name) = ANY (missing)
        OR (name NOT IN ('as_of','source_as_of','conditions','payment_cycle','package_binding','comparison_basis_id','components')
            AND name NOT LIKE 'conditions.%' AND name = ANY (missing));
$$;

CREATE FUNCTION public.premium_condition_gaps_valid(conditions jsonb, missing text[])
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT CASE WHEN jsonb_typeof(conditions) = 'object' AND conditions <> '{}'::jsonb THEN
        NOT EXISTS (
            SELECT 1 FROM jsonb_each(conditions) AS c(name, value)
            WHERE CASE WHEN public.premium_condition_values_known(jsonb_build_object(name, value)) THEN
                public.premium_condition_marked(name, missing)
            ELSE
                NOT ('conditions' = ANY (missing) OR public.premium_condition_marked(name, missing))
            END
        ) AND (
            NOT ('conditions' = ANY (missing))
            OR NOT public.premium_condition_values_known(conditions)
            OR EXISTS (
                SELECT 1 FROM unnest(missing) AS m(marker)
                WHERE marker NOT IN ('as_of','source_as_of','conditions','payment_cycle','package_binding','comparison_basis_id','components')
            )
        )
    ELSE 'conditions' = ANY (missing) END;
$$;

ALTER TABLE public.premium_observation
    ADD CONSTRAINT chk_premium_condition_value_types CHECK (
        NOT (conditions @? '$.keyvalue() ? (@.value.type() != "string")')
    ) NOT VALID,
    DROP CONSTRAINT chk_premium_missing_conditions,
    ADD CONSTRAINT chk_premium_missing_conditions CHECK (
        public.premium_condition_gaps_valid(conditions, missing_dimensions)
    ) NOT VALID,
    ADD CONSTRAINT chk_premium_reported_dimensions CHECK (
        (payment_cycle IS NULL) = ('payment_cycle' = ANY (missing_dimensions))
        AND (comparison_basis_id IS NULL) = ('comparison_basis_id' = ANY (missing_dimensions))
        AND NOT (array_to_json(missing_dimensions)::jsonb @? '$[*] ? (@ like_regex "^(conditions[.])?[[:space:]]*$")')
    ) NOT VALID;

CREATE FUNCTION public.premium_basis_guard()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE dimensions text[];
BEGIN
    SELECT required_condition_dimensions INTO dimensions
    FROM public.premium_comparison_basis WHERE id = NEW.comparison_basis_id;
    IF NEW.comparison_eligible AND NOT FOUND THEN
        RAISE EXCEPTION 'chk_premium_basis_conditions: eligible observation needs a registered comparison basis'
            USING ERRCODE = '23514', CONSTRAINT = 'chk_premium_basis_conditions';
    END IF;
    IF FOUND AND NOT ('conditions' = ANY (NEW.missing_dimensions)) AND EXISTS (
        SELECT 1 FROM unnest(dimensions) AS d(name)
        WHERE NOT coalesce(NEW.conditions ? name, false)
          AND NOT public.premium_condition_marked(name, NEW.missing_dimensions)
    ) THEN
        RAISE EXCEPTION 'chk_premium_basis_conditions: missing required basis conditions need a declared gap'
            USING ERRCODE = '23514', CONSTRAINT = 'chk_premium_basis_conditions';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER premium_basis_guard AFTER INSERT ON public.premium_observation
    FOR EACH ROW WHEN (NEW.comparison_basis_id IS NOT NULL)
    EXECUTE FUNCTION public.premium_basis_guard();

-- Recheck 08 observations against the registered definition without changing
-- their qualification flag or the content used by frozen release replay.
CREATE OR REPLACE VIEW public.premium_comparison_candidates WITH (security_invoker = true) AS
SELECT p.* FROM public.premium_observation p
JOIN public.premium_comparison_basis b ON b.id = p.comparison_basis_id
WHERE p.comparison_eligible AND p.source_revision IS NOT NULL
  AND p.conditions ?& b.required_condition_dimensions
  AND public.premium_condition_values_known(p.conditions);

REVOKE ALL ON FUNCTION public.premium_basis_dimensions_valid(text[]),
    public.premium_condition_marked(text, text[]), public.premium_condition_gaps_valid(jsonb, text[]),
    public.premium_condition_values_known(jsonb), public.premium_basis_guard() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.premium_basis_dimensions_valid(text[]) TO knowledge_writer;
GRANT EXECUTE ON FUNCTION public.premium_condition_values_known(jsonb), public.premium_condition_marked(text, text[]),
    public.premium_condition_gaps_valid(jsonb, text[])
    TO data_writer, knowledge_writer, personal;
GRANT EXECUTE ON FUNCTION public.premium_basis_guard() TO data_writer, knowledge_writer;
GRANT SELECT ON public.premium_comparison_basis TO data_writer, knowledge_writer, personal;
GRANT INSERT ON public.premium_comparison_basis TO knowledge_writer;
