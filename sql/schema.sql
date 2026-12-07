-- =============================================================================
-- Esquema Estrella (Star Schema) para Monitoreo de Canales Bancarios
-- Compatible con PostgreSQL 14+
-- =============================================================================

CREATE TABLE IF NOT EXISTS dim_date (
    date_key     INTEGER PRIMARY KEY,         -- Formato YYYYMMDD (ej. 20250915)
    full_date    DATE NOT NULL UNIQUE,
    year         SMALLINT NOT NULL,
    quarter      SMALLINT NOT NULL,
    month        SMALLINT NOT NULL,
    month_name   VARCHAR(20) NOT NULL,
    day_of_week  SMALLINT NOT NULL,           -- 0=Lunes ... 6=Domingo
    day_name     VARCHAR(20) NOT NULL,
    is_weekend   BOOLEAN NOT NULL,
    is_payday    BOOLEAN NOT NULL             -- Quincenas (15, 30, 31)
);

CREATE TABLE IF NOT EXISTS dim_channel (
    channel_id    INTEGER PRIMARY KEY,
    channel_code  VARCHAR(10) NOT NULL UNIQUE,
    channel_name  VARCHAR(60) NOT NULL,
    channel_type  VARCHAR(20) NOT NULL,       -- Digital / Físico / Asistido
    sla_ms        INTEGER NOT NULL            -- Umbral máximo esperado (ms)
);

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_id        INTEGER PRIMARY KEY,
    segment            VARCHAR(30) NOT NULL,  -- Personas / Pymes / Preferente
    city               VARCHAR(50) NOT NULL,
    age_group          VARCHAR(15) NOT NULL,
    registration_date  DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_transactions (
    transaction_id    BIGINT PRIMARY KEY,
    date_key          INTEGER NOT NULL REFERENCES dim_date(date_key),
    timestamp         TIMESTAMP NOT NULL,
    hour              SMALLINT NOT NULL,
    customer_id       INTEGER NOT NULL REFERENCES dim_customer(customer_id),
    channel_id        INTEGER NOT NULL REFERENCES dim_channel(channel_id),
    transaction_type  VARCHAR(40) NOT NULL,
    amount_cop        NUMERIC(14, 2) NOT NULL CHECK (amount_cop >= 0),
    status            VARCHAR(15) NOT NULL CHECK (status IN ('success', 'failed')),
    is_failed         SMALLINT NOT NULL CHECK (is_failed IN (0, 1)),
    failure_reason    VARCHAR(80) NOT NULL,
    response_time_ms  INTEGER NOT NULL CHECK (response_time_ms > 0)
);

CREATE TABLE IF NOT EXISTS fact_tickets (
    ticket_id         BIGINT PRIMARY KEY,
    date_key          INTEGER NOT NULL REFERENCES dim_date(date_key),
    created_at        TIMESTAMP NOT NULL,
    customer_id       INTEGER NOT NULL REFERENCES dim_customer(customer_id),
    channel_id        INTEGER NOT NULL REFERENCES dim_channel(channel_id),
    category          VARCHAR(60) NOT NULL,
    resolution_hours  NUMERIC(6, 1) NOT NULL CHECK (resolution_hours >= 0),
    csat_score        SMALLINT NOT NULL CHECK (csat_score BETWEEN 1 AND 5)
);

-- Índices para acelerar consultas analíticas y tableros
CREATE INDEX IF NOT EXISTS idx_tx_date_channel ON fact_transactions (date_key, channel_id);
CREATE INDEX IF NOT EXISTS idx_tx_status       ON fact_transactions (status);
CREATE INDEX IF NOT EXISTS idx_tk_date_channel ON fact_tickets (date_key, channel_id);
