-- =============================================================================
-- Consultas SQL de KPIs para Monitoreo de Canales Bancarios (PostgreSQL)
-- Demuestra uso de CTEs, funciones de ventana (LAG, ROW_NUMBER) y percentiles.
-- =============================================================================

-- 1. Disponibilidad / Tasa de éxito, tiempo promedio y P95 por canal
WITH channel_metrics AS (
    SELECT
        c.channel_id,
        c.channel_code,
        c.channel_name,
        c.channel_type,
        c.sla_ms,
        COUNT(*) AS total_tx,
        SUM(t.is_failed) AS failed_tx,
        ROUND(100.0 * (COUNT(*) - SUM(t.is_failed)) / COUNT(*), 2) AS success_rate_pct,
        ROUND(100.0 * SUM(t.is_failed) / COUNT(*), 2) AS failure_rate_pct,
        ROUND(AVG(t.response_time_ms), 1) AS avg_response_ms,
        ROUND(
            PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY t.response_time_ms)::NUMERIC,
            1
        ) AS p95_response_ms,
        ROUND(
            100.0 * AVG(CASE WHEN t.response_time_ms > c.sla_ms THEN 1.0 ELSE 0.0 END),
            2
        ) AS sla_breach_pct
    FROM fact_transactions t
    JOIN dim_channel c ON t.channel_id = c.channel_id
    GROUP BY c.channel_id, c.channel_code, c.channel_name, c.channel_type, c.sla_ms
)
SELECT
    *,
    CASE WHEN success_rate_pct >= 97.0 THEN 'Cumple' ELSE 'En alerta' END AS target_status
FROM channel_metrics
ORDER BY success_rate_pct ASC;


-- 2. Tendencia mensual de tasa de fallo y variación mes a mes (MoM) usando LAG
WITH monthly_stats AS (
    SELECT
        d.year,
        d.month,
        d.month_name,
        COUNT(*) AS total_tx,
        SUM(t.is_failed) AS failed_tx,
        ROUND(100.0 * SUM(t.is_failed) / COUNT(*), 2) AS failure_rate_pct,
        ROUND(AVG(t.response_time_ms), 1) AS avg_response_ms
    FROM fact_transactions t
    JOIN dim_date d ON t.date_key = d.date_key
    GROUP BY d.year, d.month, d.month_name
)
SELECT
    year,
    month,
    month_name,
    total_tx,
    failed_tx,
    failure_rate_pct,
    LAG(failure_rate_pct) OVER (ORDER BY year, month) AS prev_month_failure_pct,
    ROUND(
        failure_rate_pct - LAG(failure_rate_pct) OVER (ORDER BY year, month),
        2
    ) AS mom_diff_pp,
    avg_response_ms
FROM monthly_stats
ORDER BY year, month;


-- 3. Top 3 motivos de fallo por canal usando ROW_NUMBER()
WITH reason_counts AS (
    SELECT
        c.channel_name,
        t.failure_reason,
        COUNT(*) AS total_failures,
        ROW_NUMBER() OVER (
            PARTITION BY c.channel_name
            ORDER BY COUNT(*) DESC
        ) AS rn
    FROM fact_transactions t
    JOIN dim_channel c ON t.channel_id = c.channel_id
    WHERE t.is_failed = 1
    GROUP BY c.channel_name, t.failure_reason
)
SELECT
    channel_name,
    rn AS rank_in_channel,
    failure_reason,
    total_failures
FROM reason_counts
WHERE rn <= 3
ORDER BY channel_name, rn;


-- 4. Volumen de tickets PQRS, tiempo promedio de resolución y CSAT por canal
SELECT
    c.channel_name,
    COUNT(tk.ticket_id) AS total_tickets,
    ROUND(AVG(tk.resolution_hours), 1) AS avg_resolution_hours,
    ROUND(AVG(tk.csat_score), 2) AS avg_csat,
    ROUND(
        100.0 * AVG(CASE WHEN tk.csat_score <= 2 THEN 1.0 ELSE 0.0 END),
        2
    ) AS dissatisfied_pct
FROM fact_tickets tk
JOIN dim_channel c ON tk.channel_id = c.channel_id
GROUP BY c.channel_name
ORDER BY total_tickets DESC;


-- 5. Análisis de fricción por franja horaria (hora pico vs valle)
SELECT
    CASE
        WHEN t.hour BETWEEN 11 AND 13 OR t.hour BETWEEN 17 AND 19 THEN 'Hora Pico'
        ELSE 'Hora Valle'
    END AS time_band,
    COUNT(*) AS total_tx,
    ROUND(100.0 * SUM(t.is_failed) / COUNT(*), 2) AS failure_rate_pct,
    ROUND(AVG(t.response_time_ms), 1) AS avg_response_ms
FROM fact_transactions t
GROUP BY 1
ORDER BY failure_rate_pct DESC;
