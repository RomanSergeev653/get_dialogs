CREATE TABLE IF NOT EXISTS talks (
    talk_id              BIGINT PRIMARY KEY,
    -- Unix timestamp из API
    created_at           BIGINT,
    updated_at           BIGINT,
    -- Человекочитаемые даты (удобно для CSV)
    created_at_dt        TIMESTAMPTZ,
    updated_at_dt        TIMESTAMPTZ,
    rate                 INT,
    contact_id           BIGINT,
    chat_id              TEXT,
    entity_id            BIGINT,
    entity_type          TEXT,
    status               TEXT,
    is_in_work           BOOLEAN,
    is_read              BOOLEAN,
    origin               TEXT,
    source_id            BIGINT,
    account_id           BIGINT,
    -- ID из _embedded (первый элемент массива, если есть)
    embedded_contact_id  BIGINT,
    embedded_lead_id     BIGINT,
    embedded_customer_id BIGINT,
    -- Полный ответ API
    raw                  JSONB NOT NULL,
    fetched_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_talks_contact_id ON talks (contact_id);
CREATE INDEX IF NOT EXISTS idx_talks_entity ON talks (entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_talks_created_at ON talks (created_at);
CREATE INDEX IF NOT EXISTS idx_talks_created_at_dt ON talks (created_at_dt);

-- Плоский вид для CSV-выгрузки (без raw)
CREATE OR REPLACE VIEW talks_flat AS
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

CREATE TABLE IF NOT EXISTS export_progress (
    id                  INT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    start_id            BIGINT,
    end_id              BIGINT,
    last_processed_id   BIGINT,
    next_id             BIGINT,
    scanned             BIGINT NOT NULL DEFAULT 0,
    ok_count            BIGINT NOT NULL DEFAULT 0,
    not_found_count     BIGINT NOT NULL DEFAULT 0,
    error_count         BIGINT NOT NULL DEFAULT 0,
    updated_at          TIMESTAMPTZ
);

INSERT INTO export_progress (id) VALUES (1) ON CONFLICT (id) DO NOTHING;
