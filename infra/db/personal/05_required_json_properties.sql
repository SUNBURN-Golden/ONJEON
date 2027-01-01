-- Key presence alone accepts JSON null. Strip nulls only for the required-key checks,
-- retaining the original component so unknown amounts can still be explicitly null.
CREATE OR REPLACE FUNCTION personal.components_valid(c jsonb) RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE e jsonb;
BEGIN
  IF jsonb_typeof(c) IS DISTINCT FROM 'array' THEN RETURN false; END IF;
  FOR e IN SELECT value FROM jsonb_array_elements(c) LOOP
    IF jsonb_typeof(e) <> 'object' OR NOT (jsonb_strip_nulls(e) ?& ARRAY['cov_ref', 'value_state', 'fact_source', 'confirm_party', 'as_of']) THEN RETURN false; END IF;
    PERFORM (e ->> 'fact_source')::vocab_fact_source, (e ->> 'confirm_party')::vocab_confirm_party,
            (e ->> 'value_state')::vocab_value_state;
    IF (e ->> 'value_state') IN ('observed', 'derived') THEN
      IF NOT (e ? 'insured_amount_krw')
         OR jsonb_typeof(e -> 'insured_amount_krw') <> 'number'
         OR (e ->> 'insured_amount_krw')::numeric < 0
         OR (e ->> 'insured_amount_krw')::numeric <> trunc((e ->> 'insured_amount_krw')::numeric) THEN RETURN false; END IF;
      IF e ? 'unknown_reason' THEN RETURN false; END IF;
    ELSE
      IF (e ? 'insured_amount_krw') AND (e -> 'insured_amount_krw') <> 'null'::jsonb THEN RETURN false; END IF;
      IF NOT (e ? 'unknown_reason')
         OR jsonb_typeof(e -> 'unknown_reason') <> 'string'
         OR (e ->> 'unknown_reason') !~ '[^[:space:]]' THEN RETURN false; END IF;
    END IF;
  END LOOP;
  RETURN true;
END $$;

CREATE OR REPLACE FUNCTION personal.plan_items_valid(c jsonb) RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE e jsonb;
BEGIN
  IF jsonb_typeof(c) IS DISTINCT FROM 'array' THEN RETURN false; END IF;
  FOR e IN SELECT value FROM jsonb_array_elements(c) LOOP
    IF jsonb_typeof(e) <> 'object' OR (e ->> 'action') IS NULL THEN RETURN false; END IF;
    PERFORM (e ->> 'action')::vocab_plan_action;
  END LOOP;
  RETURN true;
END $$;

CREATE OR REPLACE FUNCTION personal.unknown_overlap_valid(c jsonb) RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE e jsonb;
BEGIN
  IF jsonb_typeof(c) IS DISTINCT FROM 'array' THEN RETURN false; END IF;
  FOR e IN SELECT value FROM jsonb_array_elements(c) LOOP
    IF jsonb_typeof(e) <> 'object' OR NOT (jsonb_strip_nulls(e) ?& ARRAY['ref', 'state'])
       OR (e ->> 'state') NOT IN ('not_found', 'hold', 'conflicting', 'ambiguous', 'input_missing') THEN RETURN false; END IF;
  END LOOP;
  RETURN true;
END $$;

CREATE OR REPLACE FUNCTION personal.deletion_steps_valid(c jsonb) RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE e jsonb;
BEGIN
  IF jsonb_typeof(c) IS DISTINCT FROM 'array' THEN RETURN false; END IF;
  FOR e IN SELECT value FROM jsonb_array_elements(c) LOOP
    IF jsonb_typeof(e) <> 'object' OR NOT (jsonb_strip_nulls(e) ?& ARRAY['target', 'state'])
       OR (e ->> 'target') NOT IN ('raw', 'extracted', 'index', 'cache', 'derived', 'external')
       OR (e ->> 'state') NOT IN ('pending', 'done', 'failed') THEN RETURN false; END IF;
  END LOOP;
  RETURN true;
END $$;

-- Recheck existing rows as well. Replacing a function alone does not revalidate CHECKs.
ALTER TABLE personal.contract_snapshot
  DROP CONSTRAINT contract_snapshot_components_check,
  ADD CONSTRAINT contract_snapshot_components_check CHECK (personal.components_valid(components));
ALTER TABLE personal.plan
  DROP CONSTRAINT plan_items_check,
  ADD CONSTRAINT plan_items_check CHECK (personal.plan_items_valid(items));
ALTER TABLE personal.deletion_job
  DROP CONSTRAINT deletion_job_steps_check,
  ADD CONSTRAINT deletion_job_steps_check CHECK (personal.deletion_steps_valid(steps));
ALTER TABLE personal.conclusion_dependency
  DROP CONSTRAINT conclusion_dependency_unknown_overlap_check,
  ADD CONSTRAINT conclusion_dependency_unknown_overlap_check CHECK (personal.unknown_overlap_valid(unknown_overlap)),
  DROP CONSTRAINT conclusion_dependency_deps_check,
  ADD CONSTRAINT conclusion_dependency_deps_check CHECK (
    jsonb_typeof(deps) = 'object'
    AND jsonb_strip_nulls(deps) ?& ARRAY['assertions', 'facts', 'rules', 'criteria']
  );
