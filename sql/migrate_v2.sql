-- Миграция для уже созданной базы (docker compose exec postgres psql -U amo_talks -d amo_talks -f /path/migrate_v2.sql)
-- Или: cat sql/migrate_v2.sql | docker compose exec -T postgres psql -U amo_talks -d amo_talks

ALTER TABLE talks ADD COLUMN IF NOT EXISTS created_at_dt TIMESTAMPTZ;
ALTER TABLE talks ADD COLUMN IF NOT EXISTS updated_at_dt TIMESTAMPTZ;
ALTER TABLE talks ADD COLUMN IF NOT EXISTS embedded_contact_id BIGINT;
ALTER TABLE talks ADD COLUMN IF NOT EXISTS embedded_lead_id BIGINT;
ALTER TABLE talks ADD COLUMN IF NOT EXISTS embedded_customer_id BIGINT;

-- Перенос данных из JSONB embedded в плоские колонки (если старые колонки есть)
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'talks' AND column_name = 'embedded_contacts'
    ) THEN
        UPDATE talks SET
            embedded_contact_id = (embedded_contacts->0->>'id')::BIGINT,
            embedded_lead_id = (embedded_leads->0->>'id')::BIGINT,
            embedded_customer_id = (embedded_customers->0->>'id')::BIGINT
        WHERE embedded_contact_id IS NULL;
    END IF;
END $$;

UPDATE talks SET
    created_at_dt = to_timestamp(created_at) AT TIME ZONE 'UTC',
    updated_at_dt = to_timestamp(updated_at) AT TIME ZONE 'UTC'
WHERE created_at IS NOT NULL AND created_at_dt IS NULL;

DROP INDEX IF EXISTS idx_talks_created_at_dt;
CREATE INDEX IF NOT EXISTS idx_talks_created_at_dt ON talks (created_at_dt);

DROP VIEW IF EXISTS talks_flat;
CREATE VIEW talks_flat AS
SELECT
    talk_id,
    created_at,
    updated_at,
    created_at_dt,
    updated_at_dt,
    rate,
    contact_id,
    chat_id,
    entity_id,
    entity_type,
    status,
    is_in_work,
    is_read,
    origin,
    source_id,
    account_id,
    embedded_contact_id,
    embedded_lead_id,
    embedded_customer_id,
    fetched_at
FROM talks;

-- Старые JSONB-колонки можно удалить после проверки:
-- ALTER TABLE talks DROP COLUMN IF EXISTS embedded_contacts;
-- ALTER TABLE talks DROP COLUMN IF EXISTS embedded_leads;
-- ALTER TABLE talks DROP COLUMN IF EXISTS embedded_customers;
