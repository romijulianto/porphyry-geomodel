-- Audit columns and the trigger that maintains them (applied after schema.sql by PostgisLoader).
--
-- Every table of the geodb schema gets created_at, created_by, updated_at and updated_by. A BEFORE
-- INSERT OR UPDATE trigger sets them, so a client cannot write them: on INSERT both pairs are
-- stamped; on UPDATE the created_* pair is kept from the old row and the updated_* pair is
-- re-stamped. "By" is current_user, the role in effect (SET ROLE changes it, which is what the role
-- tests rely on); now() is the start time of the transaction.
-- No percent sign anywhere in these files: the loader sends them to the driver without parameters.
SET search_path TO geodb, public;

CREATE OR REPLACE FUNCTION geodb.audit_stamp() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        NEW.created_at := now();
        NEW.created_by := current_user;
    ELSE
        NEW.created_at := OLD.created_at;
        NEW.created_by := OLD.created_by;
    END IF;
    NEW.updated_at := now();
    NEW.updated_by := current_user;
    RETURN NEW;
END
$$;

DO $$
DECLARE
    t record;
BEGIN
    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'geodb' ORDER BY tablename LOOP
        EXECUTE 'ALTER TABLE geodb.' || quote_ident(t.tablename)
            || ' ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now(),'
            || ' ADD COLUMN IF NOT EXISTS created_by text NOT NULL DEFAULT current_user,'
            || ' ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now(),'
            || ' ADD COLUMN IF NOT EXISTS updated_by text NOT NULL DEFAULT current_user';
        EXECUTE 'DROP TRIGGER IF EXISTS trg_audit ON geodb.' || quote_ident(t.tablename);
        EXECUTE 'CREATE TRIGGER trg_audit BEFORE INSERT OR UPDATE ON geodb.'
            || quote_ident(t.tablename)
            || ' FOR EACH ROW EXECUTE FUNCTION geodb.audit_stamp()';
    END LOOP;
END
$$;
