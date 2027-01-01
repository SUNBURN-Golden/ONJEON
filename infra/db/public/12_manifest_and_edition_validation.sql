-- Validate new immutable records without rewriting frozen releases or blocking withdrawals.
CREATE OR REPLACE FUNCTION public.edition_parts_valid(p jsonb) RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE e jsonb;
BEGIN
  IF p IS NULL OR jsonb_typeof(p) <> 'array' OR jsonb_array_length(p) < 1 THEN RETURN false; END IF;
  FOR e IN SELECT value FROM jsonb_array_elements(p) LOOP
    IF jsonb_typeof(e) <> 'object' OR jsonb_typeof(e -> 'role') IS DISTINCT FROM 'string'
       OR (e ->> 'role') !~ '^[a-z][a-z0-9_]*$'
       OR jsonb_typeof(e -> 'fingerprint') IS DISTINCT FROM 'object'
       OR (e #>> '{fingerprint,rule}') IS NULL
       OR jsonb_typeof(e #> '{fingerprint,sha256}') IS DISTINCT FROM 'string'
       OR (e #>> '{fingerprint,sha256}') !~ '^[0-9a-f]{64}$' THEN
      RETURN false;
    END IF;
  END LOOP;
  RETURN true;
END $$;

CREATE OR REPLACE FUNCTION public.release_manifest_guard() RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
  k text; tbl text; bad text; ids text[];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'append_only: DELETE on release_manifest is not allowed; withdraw instead' USING ERRCODE = '55000', CONSTRAINT = 'append_only';
  END IF;
  IF NEW.superseded_by = NEW.release_id THEN
    RAISE EXCEPTION 'append_only: a release cannot supersede itself' USING ERRCODE = '55000', CONSTRAINT = 'append_only';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF (to_jsonb(NEW) - 'superseded_by' - 'withdrawn_at' - 'withdrawal_reason') IS DISTINCT FROM
       (to_jsonb(OLD) - 'superseded_by' - 'withdrawn_at' - 'withdrawal_reason') THEN
      RAISE EXCEPTION 'append_only: a frozen release changes only superseded_by and withdrawal fields' USING ERRCODE = '55000', CONSTRAINT = 'append_only';
    END IF;
    -- 철회·대체는 한 방향이다: 철회를 되돌리거나 사유를 바꾸지 못하고, 대체 대상은 한 번만 정하며 자기 자신일 수 없다.
    IF OLD.withdrawn_at IS NOT NULL AND (NEW.withdrawn_at IS DISTINCT FROM OLD.withdrawn_at OR NEW.withdrawal_reason IS DISTINCT FROM OLD.withdrawal_reason) THEN
      RAISE EXCEPTION 'append_only: a withdrawal cannot be undone or changed' USING ERRCODE = '55000', CONSTRAINT = 'append_only';
    END IF;
    IF OLD.superseded_by IS NOT NULL AND NEW.superseded_by IS DISTINCT FROM OLD.superseded_by THEN
      RAISE EXCEPTION 'append_only: superseded_by is set once' USING ERRCODE = '55000', CONSTRAINT = 'append_only';
    END IF;
    RETURN NEW;
  END IF;

  IF NEW.members -> 'criteria_release_ref' = 'null'::jsonb THEN
    RAISE EXCEPTION 'chk_release_members: members.criteria_release_ref cannot be null' USING ERRCODE = '23514', CONSTRAINT = 'chk_release_members';
  END IF;
  FOR k, tbl IN VALUES ('raw_assets', 'raw_asset'), ('segments', 'document_segment'), ('terms_editions', 'terms_edition'), ('terms_lineages', 'terms_lineage'),
                       ('clauses', 'clause'), ('nodes', 'node'), ('assertions', 'assertion'), ('conflicts', 'conflict'), ('gaps', 'gap'),
                       ('premium_observations', 'premium_observation') LOOP
    IF jsonb_typeof(NEW.members -> k) IS DISTINCT FROM 'array' THEN
      RAISE EXCEPTION 'chk_release_members: members.% must be an array', k USING ERRCODE = '23514', CONSTRAINT = 'chk_release_members';
    END IF;
    ids := ARRAY(SELECT jsonb_array_elements_text(NEW.members -> k));
    -- A JSON null becomes SQL NULL and cannot be detected by the missing-ID check below.
    IF array_position(ids, NULL) IS NOT NULL THEN
      RAISE EXCEPTION 'chk_release_members: members.% cannot contain null', k USING ERRCODE = '23514', CONSTRAINT = 'chk_release_members';
    END IF;
    IF ids IS DISTINCT FROM (SELECT coalesce(array_agg(DISTINCT x COLLATE "C" ORDER BY x COLLATE "C"), '{}') FROM unnest(ids) AS x) THEN
      RAISE EXCEPTION 'chk_release_members: members.% must be sorted and unique', k USING ERRCODE = '23514', CONSTRAINT = 'chk_release_members';
    END IF;
    EXECUTE format('SELECT m FROM unnest($1) AS m WHERE NOT EXISTS (SELECT 1 FROM %I t WHERE t.id = m) LIMIT 1', tbl) INTO bad USING ids;
    IF bad IS NOT NULL THEN
      RAISE EXCEPTION 'chk_release_members: members.% references a row that is not stored: %', k, bad USING ERRCODE = '23503', CONSTRAINT = 'chk_release_members';
    END IF;
  END LOOP;

  IF NEW.release_kind = 'production' THEN
    SELECT a.id INTO bad
      FROM assertion a LEFT JOIN review_decision d ON d.id = a.review_decision_id
     WHERE a.id IN (SELECT jsonb_array_elements_text(NEW.members -> 'assertions'))
       AND (a.origin = 'fixture' OR d.environment = 'test') LIMIT 1;
    IF bad IS NULL THEN
      SELECT p.id INTO bad
        FROM premium_observation p LEFT JOIN review_decision d ON d.id = p.review_decision_id
       WHERE p.id IN (SELECT jsonb_array_elements_text(NEW.members -> 'premium_observations'))
         AND (p.origin = 'fixture' OR d.environment = 'test') LIMIT 1;
    END IF;
    IF bad IS NULL THEN
      SELECT n.id INTO bad FROM node n WHERE n.id IN (SELECT jsonb_array_elements_text(NEW.members -> 'nodes')) AND n.origin = 'fixture' LIMIT 1;
    END IF;
    IF bad IS NOT NULL THEN
      RAISE EXCEPTION 'chk_release_production_clean: production release contains fixture or test-environment row %', bad USING ERRCODE = '23514', CONSTRAINT = 'chk_release_production_clean';
    END IF;
  END IF;
  RETURN NEW;
END $$;
