-- Bind every optional parent reference to the same person, including corrections.
ALTER TABLE personal.upload ADD UNIQUE (person_id, id);
ALTER TABLE personal.contract_snapshot
    ADD UNIQUE (person_id, id),
    DROP CONSTRAINT contract_snapshot_upload_id_fkey,
    ADD CONSTRAINT snapshot_upload_owner FOREIGN KEY (person_id, upload_id)
        REFERENCES personal.upload (person_id, id);
ALTER TABLE personal.evaluation
    DROP CONSTRAINT evaluation_contract_snapshot_id_fkey,
    ADD CONSTRAINT evaluation_snapshot_owner FOREIGN KEY (person_id, contract_snapshot_id)
        REFERENCES personal.contract_snapshot (person_id, id);
ALTER TABLE personal.plan
    DROP CONSTRAINT plan_contract_snapshot_id_fkey,
    ADD CONSTRAINT plan_snapshot_owner FOREIGN KEY (person_id, contract_snapshot_id)
        REFERENCES personal.contract_snapshot (person_id, id);
ALTER TABLE personal.user_assumption
    ADD UNIQUE (person_id, id, version),
    DROP CONSTRAINT fk_assumption_supersedes,
    ADD CONSTRAINT fk_assumption_supersedes FOREIGN KEY (person_id, id, supersedes_version)
        REFERENCES personal.user_assumption (person_id, id, version);

REVOKE UPDATE ON personal.deletion_job FROM personal;
GRANT UPDATE (steps, late_writes_rejected_count) ON personal.deletion_job TO personal;
CREATE FUNCTION personal.guard_deletion_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (NEW.id, NEW.person_id, NEW.requested_at) IS DISTINCT FROM (OLD.id, OLD.person_id, OLD.requested_at) THEN
    RAISE EXCEPTION 'immutable deletion identity';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_deletion_identity BEFORE UPDATE ON personal.deletion_job
  FOR EACH ROW EXECUTE FUNCTION personal.guard_deletion_identity();
