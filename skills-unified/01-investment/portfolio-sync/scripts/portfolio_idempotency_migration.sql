-- Apply only after confirming the existing execution identity has no duplicates.
-- The quarantine table preserves removed events and must already exist.
BEGIN;
CREATE UNIQUE INDEX IF NOT EXISTS portfolio_execution_identity_unique
    ON portfolio_publication.events ((payload->>'execution_id'))
    WHERE kind = 'execution' AND payload->>'execution_id' IS NOT NULL;

CREATE OR REPLACE FUNCTION portfolio_publication.reject_quarantined_event()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, portfolio_publication AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM portfolio_publication.quarantined_events q
               WHERE q.event_id = NEW.event_id OR (NEW.kind = 'execution' AND q.kind = 'execution'
                     AND NEW.payload->>'execution_id' IS NOT NULL
                     AND q.payload->>'execution_id' = NEW.payload->>'execution_id')) THEN
        RAISE EXCEPTION 'quarantined event cannot be republished';
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION portfolio_publication.reject_quarantined_event() FROM PUBLIC, anon, authenticated;
CREATE OR REPLACE TRIGGER portfolio_reject_quarantined_event
    BEFORE INSERT OR UPDATE ON portfolio_publication.events
    FOR EACH ROW EXECUTE FUNCTION portfolio_publication.reject_quarantined_event();
COMMIT;
