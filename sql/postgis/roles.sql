-- Roles and grants (applied last by PostgisLoader).
--
-- geodb_reader  may SELECT from every table and view of the schema and nothing else.
-- geodb_editor  is a reader that may also INSERT, UPDATE and DELETE on the data tables. The std_*
--               code tables stay read-only for it: code lists change by a migration, not by editing.
--
-- Both roles are NOLOGIN group roles and carry no password. An operator creates a login per person
-- or service OUTSIDE this repository, with the password typed at a prompt or taken from a secret
-- store, and joins it to a group, for example (psql, run by the database administrator):
--     CREATE ROLE some_analyst LOGIN IN ROLE geodb_reader;
--     \password some_analyst
-- Roles belong to the cluster, not to the schema: dropping the geodb schema keeps them.
SET search_path TO geodb, public;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'geodb_reader') THEN
        CREATE ROLE geodb_reader NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'geodb_editor') THEN
        CREATE ROLE geodb_editor NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA geodb TO geodb_reader, geodb_editor;
GRANT SELECT ON ALL TABLES IN SCHEMA geodb TO geodb_reader, geodb_editor;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA geodb TO geodb_reader, geodb_editor;

DO $$
DECLARE
    t record;
BEGIN
    FOR t IN
        SELECT tablename FROM pg_tables
        WHERE schemaname = 'geodb' AND left(tablename, 4) <> 'std_'
    LOOP
        EXECUTE 'GRANT INSERT, UPDATE, DELETE ON geodb.' || quote_ident(t.tablename)
            || ' TO geodb_editor';
    END LOOP;
END
$$;

ALTER DEFAULT PRIVILEGES IN SCHEMA geodb GRANT SELECT ON TABLES TO geodb_reader, geodb_editor;
