-- Dedicated publication database contract. Apply as an owner, never as a reader.
BEGIN;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'portfolio_reader') THEN
        CREATE ROLE portfolio_reader NOLOGIN;
    END IF;
END $$;
REVOKE portfolio_reader FROM anon, authenticated;
CREATE SCHEMA IF NOT EXISTS portfolio_publication;
REVOKE ALL ON SCHEMA portfolio_publication FROM PUBLIC, anon, authenticated, service_role, portfolio_reader;
GRANT USAGE ON SCHEMA portfolio_publication TO portfolio_reader, service_role;

CREATE TABLE IF NOT EXISTS portfolio_publication.events (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id text NOT NULL UNIQUE,
    kind text NOT NULL CHECK (kind IN ('execution', 'snapshot')),
    source_time timestamptz NOT NULL,
    payload jsonb NOT NULL,
    published_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS portfolio_publication.quarantined_events (
    seq bigint PRIMARY KEY,
    event_id text NOT NULL,
    kind text NOT NULL,
    source_time timestamptz NOT NULL,
    payload jsonb NOT NULL,
    published_at timestamptz NOT NULL,
    quarantined_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    reason text NOT NULL
);
CREATE TABLE IF NOT EXISTS portfolio_publication.settings (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    execution_fields text[] NOT NULL DEFAULT '{}',
    position_fields text[] NOT NULL DEFAULT '{}',
    account_fields text[] NOT NULL DEFAULT '{}',
    CHECK (execution_fields <@ ARRAY['code','quantity','price','amount','fees','side']),
    CHECK (position_fields <@ ARRAY['code','quantity','cost','price','market_value']),
    CHECK (account_fields <@ ARRAY['assets','cash','liabilities','currency'])
);
ALTER TABLE portfolio_publication.settings ADD COLUMN IF NOT EXISTS publication_domain text;
INSERT INTO portfolio_publication.settings(singleton) VALUES (true) ON CONFLICT DO NOTHING;
REVOKE ALL ON ALL TABLES IN SCHEMA portfolio_publication FROM PUBLIC, anon, authenticated, service_role, portfolio_reader;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA portfolio_publication FROM PUBLIC, anon, authenticated, service_role, portfolio_reader;

CREATE OR REPLACE FUNCTION portfolio_publication.publish(p_event_id text, p_kind text, p_source_time timestamptz, p_payload jsonb)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, portfolio_publication AS $$
DECLARE existing portfolio_publication.events%ROWTYPE; config portfolio_publication.settings%ROWTYPE; result bigint; pos jsonb; domain text;
BEGIN
    IF p_event_id IS NULL OR p_event_id = '' OR p_kind NOT IN ('execution','snapshot') OR p_kind IS NULL
       OR p_source_time IS NULL OR jsonb_typeof(p_payload) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'invalid event';
    END IF;
    -- Serialize retries as well as new events, before checking the current projection.
    PERFORM pg_advisory_xact_lock(527894332145001::bigint);
    domain := current_setting('portfolio_publication.domain', true);
    IF domain IS NULL OR domain !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'publication domain required';
    END IF;
    SELECT * INTO STRICT config FROM portfolio_publication.settings WHERE singleton FOR UPDATE;
    IF config.publication_domain IS NULL THEN
        IF EXISTS (SELECT 1 FROM portfolio_publication.events) THEN
            RAISE EXCEPTION 'existing publication domain requires manual migration';
        END IF;
        UPDATE portfolio_publication.settings SET publication_domain = domain WHERE singleton;
    ELSIF config.publication_domain <> domain THEN
        RAISE EXCEPTION 'publication domain mismatch';
    END IF;
    SELECT * INTO existing FROM portfolio_publication.events WHERE event_id = p_event_id;
    IF FOUND THEN
        IF existing.kind IS DISTINCT FROM p_kind OR existing.source_time IS DISTINCT FROM p_source_time OR existing.payload IS DISTINCT FROM p_payload THEN
            RAISE EXCEPTION 'event id conflict';
        END IF;
        RETURN existing.seq;
    END IF;
    IF p_payload ? 'source_consistency' AND p_payload->>'source_consistency' IS DISTINCT FROM 'best_effort' THEN
        RAISE EXCEPTION 'invalid source consistency';
    END IF;
    IF EXISTS (SELECT 1 FROM jsonb_each(p_payload - ARRAY['positions','account']) AS f WHERE jsonb_typeof(f.value) IN ('object','array')) THEN
        RAISE EXCEPTION 'nested fields are not allowed';
    END IF;
    SELECT * INTO STRICT config FROM portfolio_publication.settings WHERE singleton;
    IF p_kind = 'execution' THEN
        IF p_payload - (config.execution_fields || ARRAY['execution_id','revision','fetched_at','source','source_consistency','completeness','schema_version']) <> '{}'::jsonb THEN
            RAISE EXCEPTION 'unsupported execution field';
        END IF;
    ELSE
        IF p_payload - ARRAY['snapshot_id','revision','provenance','verification_status','date_confirmed','complete','fetched_at','source','source_consistency','reconciliation','positions','account','schema_version'] <> '{}'::jsonb
           OR p_payload->>'provenance' NOT IN ('observed','reconstructed','unknown') OR p_payload->>'provenance' IS NULL
           OR (p_payload ? 'verification_status' AND p_payload->>'verification_status' IS DISTINCT FROM CASE WHEN p_payload->>'provenance' = 'observed' THEN 'observed' ELSE 'unconfirmed' END)
           OR jsonb_typeof(p_payload->'date_confirmed') IS DISTINCT FROM 'boolean'
           OR jsonb_typeof(p_payload->'complete') IS DISTINCT FROM 'boolean'
           OR jsonb_typeof(p_payload->'positions') IS DISTINCT FROM 'array'
           OR p_payload->>'snapshot_id' IS NULL OR p_payload->>'fetched_at' IS NULL
           OR COALESCE(p_payload->>'revision', '') !~ '^[1-9][0-9]{0,8}$'
           OR p_payload->>'fetched_at' !~ '(Z|[+-][0-9]{2}:[0-9]{2})$'
           OR (p_payload->>'provenance' <> 'observed' AND p_payload->'date_confirmed' = 'true'::jsonb) THEN
            RAISE EXCEPTION 'invalid snapshot';
        END IF;
        PERFORM (p_payload->>'fetched_at')::timestamptz;
        IF EXISTS (SELECT 1 FROM portfolio_publication.events WHERE kind = 'snapshot' AND payload->>'snapshot_id' = p_payload->>'snapshot_id' AND payload->>'revision' = p_payload->>'revision') THEN
            RAISE EXCEPTION 'snapshot revision conflict';
        END IF;
        FOR pos IN SELECT value FROM jsonb_array_elements(p_payload->'positions') LOOP
            IF jsonb_typeof(pos) IS DISTINCT FROM 'object' OR pos - config.position_fields <> '{}'::jsonb
               OR EXISTS (SELECT 1 FROM jsonb_each(pos) AS f WHERE jsonb_typeof(f.value) IN ('object','array')) THEN
                RAISE EXCEPTION 'unsupported position field';
            END IF;
        END LOOP;
        IF p_payload ? 'account' AND (jsonb_typeof(p_payload->'account') IS DISTINCT FROM 'object' OR (p_payload->'account') - config.account_fields <> '{}'::jsonb OR EXISTS (SELECT 1 FROM jsonb_each(p_payload->'account') AS f WHERE jsonb_typeof(f.value) IN ('object','array'))) THEN
            RAISE EXCEPTION 'unsupported account field';
        END IF;
    END IF;
    INSERT INTO portfolio_publication.events(event_id, kind, source_time, payload)
    VALUES (p_event_id, p_kind, p_source_time, p_payload) RETURNING seq INTO result;
    RETURN result;
END $$;

CREATE OR REPLACE FUNCTION portfolio_publication.project(p_kind text, p_payload jsonb)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, portfolio_publication AS $$
    SELECT CASE WHEN p_kind = 'execution' THEN
        COALESCE((SELECT jsonb_object_agg(key, value) FROM jsonb_each(p_payload) WHERE key = ANY(s.execution_fields || ARRAY['execution_id','revision','fetched_at','source','source_consistency','completeness','schema_version'])), '{}'::jsonb)
    ELSE
        (p_payload - ARRAY['positions','account']) || jsonb_build_object('positions',
            COALESCE((SELECT jsonb_agg(COALESCE((SELECT jsonb_object_agg(key,value) FROM jsonb_each(pos) WHERE key = ANY(s.position_fields)), '{}'::jsonb)) FROM jsonb_array_elements(p_payload->'positions') AS pos), '[]'::jsonb)) ||
        CASE WHEN p_payload ? 'account' THEN jsonb_build_object('account', COALESCE((SELECT jsonb_object_agg(key,value) FROM jsonb_each(p_payload->'account') WHERE key = ANY(s.account_fields)), '{}'::jsonb)) ELSE '{}'::jsonb END
    END FROM portfolio_publication.settings s WHERE singleton
$$;

CREATE OR REPLACE FUNCTION portfolio_publication.changes(p_after bigint, p_limit integer)
RETURNS TABLE(seq bigint, event_id text, kind text, source_time timestamptz, payload jsonb, published_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, portfolio_publication AS $$
    SELECT e.seq,e.event_id,e.kind,e.source_time,portfolio_publication.project(e.kind,e.payload),e.published_at FROM portfolio_publication.events e
    WHERE e.seq > p_after ORDER BY e.seq LIMIT least(greatest(p_limit, 0), 1000)
$$;

CREATE OR REPLACE FUNCTION portfolio_publication.executions(p_from timestamptz, p_to timestamptz, p_after_time timestamptz, p_after_seq bigint, p_limit integer)
RETURNS TABLE(seq bigint, event_id text, source_time timestamptz, payload jsonb, published_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, portfolio_publication AS $$
    SELECT e.seq,e.event_id,e.source_time,portfolio_publication.project(e.kind,e.payload),e.published_at FROM portfolio_publication.events e
    WHERE e.kind = 'execution' AND e.source_time >= p_from AND e.source_time < p_to
      AND (p_after_time IS NULL OR (e.source_time,e.seq) > (p_after_time,p_after_seq))
    ORDER BY e.source_time,e.seq LIMIT least(greatest(p_limit, 0), 1000)
$$;

CREATE OR REPLACE FUNCTION portfolio_publication.snapshots(p_from timestamptz, p_to timestamptz, p_after_time timestamptz, p_after_seq bigint, p_limit integer)
RETURNS TABLE(seq bigint, event_id text, source_time timestamptz, payload jsonb, published_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, portfolio_publication AS $$
    SELECT e.seq,e.event_id,e.source_time,portfolio_publication.project(e.kind,e.payload),e.published_at FROM portfolio_publication.events e
    WHERE e.kind = 'snapshot' AND e.source_time >= p_from AND e.source_time < p_to
      AND (p_after_time IS NULL OR (e.source_time,e.seq) > (p_after_time,p_after_seq))
    ORDER BY e.source_time,e.seq LIMIT least(greatest(p_limit, 0), 1000)
$$;

CREATE OR REPLACE FUNCTION portfolio_publication.current_snapshot()
RETURNS TABLE(seq bigint, event_id text, source_time timestamptz, payload jsonb, published_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, portfolio_publication AS $$
    SELECT e.seq,e.event_id,e.source_time,portfolio_publication.project(e.kind,e.payload),e.published_at
    FROM (SELECT DISTINCT ON (payload->>'snapshot_id') * FROM portfolio_publication.events
          WHERE kind = 'snapshot' ORDER BY payload->>'snapshot_id', (payload->>'revision')::integer DESC, seq DESC) e
    WHERE e.payload->>'provenance' = 'observed'
      AND e.payload->'date_confirmed' = 'true'::jsonb AND e.payload->'complete' = 'true'::jsonb
    ORDER BY e.source_time DESC, (e.payload->>'fetched_at')::timestamptz DESC, e.seq DESC LIMIT 1
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA portfolio_publication FROM PUBLIC, anon, authenticated, service_role, portfolio_reader;
GRANT EXECUTE ON FUNCTION portfolio_publication.publish(text,text,timestamptz,jsonb) TO service_role;
GRANT EXECUTE ON FUNCTION portfolio_publication.changes(bigint,integer), portfolio_publication.executions(timestamptz,timestamptz,timestamptz,bigint,integer), portfolio_publication.current_snapshot(), portfolio_publication.snapshots(timestamptz,timestamptz,timestamptz,bigint,integer) TO portfolio_reader;
COMMIT;
