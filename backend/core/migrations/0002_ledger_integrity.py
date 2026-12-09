from django.db import migrations


SQL = """
INSERT INTO core_account (kind, balance) VALUES ('SIMULATION', 0);

CREATE FUNCTION ledgerpay_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Committed ledger records are immutable' USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER ledgerpay_journal_immutable BEFORE UPDATE OR DELETE ON core_journal
FOR EACH ROW EXECUTE FUNCTION ledgerpay_immutable();
CREATE TRIGGER ledgerpay_posting_immutable BEFORE UPDATE OR DELETE ON core_posting
FOR EACH ROW EXECUTE FUNCTION ledgerpay_immutable();
CREATE TRIGGER ledgerpay_snapshot_immutable BEFORE UPDATE OR DELETE ON core_balancesnapshot
FOR EACH ROW EXECUTE FUNCTION ledgerpay_immutable();

CREATE FUNCTION ledgerpay_operation_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status <> 'PENDING' THEN
            RAISE EXCEPTION 'Terminal operation cannot be deleted' USING ERRCODE = '23514';
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.status <> 'PENDING' AND NOT (
        OLD.status = 'SUCCEEDED' AND NEW.status = 'REVERSED'
        AND (to_jsonb(OLD) - 'status') = (to_jsonb(NEW) - 'status')
    ) THEN
        RAISE EXCEPTION 'Terminal operation cannot be changed' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER ledgerpay_operation_immutable BEFORE UPDATE OR DELETE ON core_operation
FOR EACH ROW EXECUTE FUNCTION ledgerpay_operation_immutable();

CREATE FUNCTION ledgerpay_validate_journal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    operation_key uuid;
    op core_operation%ROWTYPE;
    journal_key bigint;
    debit_account bigint;
    credit_account bigint;
    owner_account bigint;
    recipient_account bigint;
    simulation_account bigint;
    original_status text;
BEGIN
    IF TG_TABLE_NAME = 'core_operation' THEN
        operation_key := NEW.id;
    ELSIF TG_TABLE_NAME = 'core_journal' THEN
        operation_key := NEW.operation_id;
    ELSE
        SELECT operation_id INTO operation_key FROM core_journal WHERE id = NEW.journal_id;
    END IF;

    SELECT * INTO op FROM core_operation WHERE id = operation_key;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    SELECT id INTO journal_key FROM core_journal WHERE operation_id = operation_key;
    IF op.status NOT IN ('SUCCEEDED', 'REVERSED') THEN
        IF journal_key IS NOT NULL THEN
            RAISE EXCEPTION 'Unposted operation has a journal' USING ERRCODE = '23514';
        END IF;
        RETURN NULL;
    END IF;

    SELECT account_id INTO owner_account FROM core_wallet WHERE id = op.owner_id;
    SELECT account_id INTO recipient_account FROM core_wallet WHERE id = op.recipient_id;
    SELECT id INTO simulation_account FROM core_account WHERE kind = 'SIMULATION';
    CASE op.kind
        WHEN 'DEPOSIT' THEN debit_account := simulation_account; credit_account := owner_account;
        WHEN 'TRANSFER' THEN debit_account := owner_account; credit_account := recipient_account;
        WHEN 'WITHDRAW' THEN debit_account := owner_account; credit_account := simulation_account;
        WHEN 'REVERSAL' THEN
            SELECT status INTO original_status FROM core_operation
              WHERE id = op.original_id AND owner_id = op.owner_id AND amount = op.amount
              AND recipient_id IS NOT DISTINCT FROM op.recipient_id;
            IF original_status IS DISTINCT FROM 'REVERSED' THEN
                RAISE EXCEPTION 'Invalid original operation' USING ERRCODE = '23514';
            END IF;
            SELECT p.account_id INTO debit_account FROM core_posting p
              JOIN core_journal j ON j.id = p.journal_id WHERE j.operation_id = op.original_id AND NOT p.debit;
            SELECT p.account_id INTO credit_account FROM core_posting p
              JOIN core_journal j ON j.id = p.journal_id WHERE j.operation_id = op.original_id AND p.debit;
    END CASE;

    IF journal_key IS NULL OR debit_account IS NULL OR credit_account IS NULL
       OR debit_account = credit_account
       OR (SELECT count(*) FROM core_posting WHERE journal_id = journal_key) <> 2
       OR NOT EXISTS (SELECT 1 FROM core_posting WHERE journal_id = journal_key
                      AND debit AND account_id = debit_account AND amount = op.amount)
       OR NOT EXISTS (SELECT 1 FROM core_posting WHERE journal_id = journal_key
                      AND NOT debit AND account_id = credit_account AND amount = op.amount) THEN
        RAISE EXCEPTION 'Journal does not match its operation' USING ERRCODE = '23514';
    END IF;
    IF op.status = 'REVERSED' AND NOT EXISTS (
        SELECT 1 FROM core_operation WHERE original_id = op.id AND status = 'SUCCEEDED'
    ) THEN
        RAISE EXCEPTION 'Compensated operation requires a posted reversal' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER ledgerpay_validate_operation AFTER INSERT OR UPDATE ON core_operation
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION ledgerpay_validate_journal();
CREATE CONSTRAINT TRIGGER ledgerpay_validate_journal AFTER INSERT ON core_journal
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION ledgerpay_validate_journal();
CREATE CONSTRAINT TRIGGER ledgerpay_validate_posting AFTER INSERT ON core_posting
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION ledgerpay_validate_journal();
"""

REVERSE = """
DROP TRIGGER ledgerpay_validate_posting ON core_posting;
DROP TRIGGER ledgerpay_validate_journal ON core_journal;
DROP TRIGGER ledgerpay_validate_operation ON core_operation;
DROP FUNCTION ledgerpay_validate_journal();
DROP TRIGGER ledgerpay_operation_immutable ON core_operation;
DROP FUNCTION ledgerpay_operation_immutable();
DROP TRIGGER ledgerpay_snapshot_immutable ON core_balancesnapshot;
DROP TRIGGER ledgerpay_posting_immutable ON core_posting;
DROP TRIGGER ledgerpay_journal_immutable ON core_journal;
DROP FUNCTION ledgerpay_immutable();
DELETE FROM core_account WHERE kind = 'SIMULATION'
    AND NOT EXISTS (SELECT 1 FROM core_posting WHERE account_id = core_account.id);
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
