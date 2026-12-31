-- Serialize sibling inserts before the deferred conflict check. An actual row
-- write also forces stale repeatable-read transactions to retry.
CREATE TABLE public.assertion_correction_lock (
    predecessor text PRIMARY KEY REFERENCES public.assertion(id)
);
REVOKE ALL ON public.assertion_correction_lock FROM PUBLIC, data_writer, knowledge_writer, criteria_writer, personal;
CREATE TRIGGER chk_no_private_ids BEFORE INSERT OR UPDATE ON public.assertion_correction_lock
    FOR EACH ROW EXECUTE FUNCTION public.chk_no_private_ids();

CREATE FUNCTION public.serialize_correction() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    INSERT INTO public.assertion_correction_lock(predecessor) VALUES (NEW.supersedes)
        ON CONFLICT (predecessor) DO UPDATE SET predecessor = EXCLUDED.predecessor;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION public.serialize_correction() FROM PUBLIC;
CREATE TRIGGER assertion_serialize_correction AFTER INSERT ON public.assertion
    FOR EACH ROW WHEN (NEW.supersedes IS NOT NULL) EXECUTE FUNCTION public.serialize_correction();
