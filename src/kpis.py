"""Cálculo de KPIs de monitoreo multicanal y detección de anomalías.

Incluye métricas de disponibilidad, latencia (promedio y P95), variación MoM,
motivos de fallo, fricción horaria, PQRS/CSAT y control estadístico diario
mediante media móvil + k desviaciones estándar (z-score).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import (
    ANOMALY_K,
    ANOMALY_MIN_VOLUME,
    ANOMALY_WINDOW_DAYS,
    SUCCESS_RATE_TARGET,
)


def compute_channel_kpis(
    fact_tx: pd.DataFrame,
    dim_channel: pd.DataFrame,
    fact_tickets: pd.DataFrame,
    target_pct: float = SUCCESS_RATE_TARGET,
) -> pd.DataFrame:
    """Calcula KPIs consolidados por canal combinando transacciones y PQRS."""
    tx_merged = fact_tx.merge(dim_channel, on="channel_id", how="left")
    tx_merged["sla_breach"] = (tx_merged["response_time_ms"] > tx_merged["sla_ms"]).astype(int)

    tx_agg = (
        tx_merged.groupby(["channel_id", "channel_code", "channel_name", "channel_type", "sla_ms"], as_index=False)
        .agg(
            total_tx=("transaction_id", "count"),
            failed_tx=("is_failed", "sum"),
            avg_response_ms=("response_time_ms", "mean"),
            p95_response_ms=("response_time_ms", lambda s: float(np.percentile(s, 95))),
            sla_breach_pct=("sla_breach", lambda s: round(100.0 * s.mean(), 2)),
        )
    )
    tx_agg["failure_rate_pct"] = (100.0 * tx_agg["failed_tx"] / tx_agg["total_tx"]).round(2)
    tx_agg["success_rate_pct"] = (100.0 - tx_agg["failure_rate_pct"]).round(2)
    tx_agg["avg_response_ms"] = tx_agg["avg_response_ms"].round(1)
    tx_agg["p95_response_ms"] = tx_agg["p95_response_ms"].round(1)
    tx_agg["meets_target"] = tx_agg["success_rate_pct"] >= target_pct

    tk_agg = (
        fact_tickets.groupby("channel_id", as_index=False)
        .agg(
            total_tickets=("ticket_id", "count"),
            avg_resolution_hours=("resolution_hours", "mean"),
            avg_csat=("csat_score", "mean"),
        )
    )
    tk_agg["avg_resolution_hours"] = tk_agg["avg_resolution_hours"].round(1)
    tk_agg["avg_csat"] = tk_agg["avg_csat"].round(2)

    summary = tx_agg.merge(tk_agg, on="channel_id", how="left").fillna(
        {"total_tickets": 0, "avg_resolution_hours": 0.0, "avg_csat": 0.0}
    )
    summary["total_tickets"] = summary["total_tickets"].astype(int)
    return summary.sort_values("total_tx", ascending=False).reset_index(drop=True)


def compute_monthly_kpis(fact_tx: pd.DataFrame, dim_date: pd.DataFrame) -> pd.DataFrame:
    """Calcula tendencia mensual de volumen, tasa de fallo y variación MoM."""
    merged = fact_tx.merge(
        dim_date[["date_key", "year", "month", "month_name"]],
        on="date_key",
        how="left",
    )
    monthly = (
        merged.groupby(["year", "month", "month_name"], as_index=False)
        .agg(
            total_tx=("transaction_id", "count"),
            failed_tx=("is_failed", "sum"),
            avg_response_ms=("response_time_ms", "mean"),
        )
        .sort_values(["year", "month"])
        .reset_index(drop=True)
    )
    monthly["failure_rate_pct"] = (100.0 * monthly["failed_tx"] / monthly["total_tx"]).round(2)
    monthly["success_rate_pct"] = (100.0 - monthly["failure_rate_pct"]).round(2)
    monthly["avg_response_ms"] = monthly["avg_response_ms"].round(1)
    monthly["mom_failure_diff_pp"] = monthly["failure_rate_pct"].diff().round(2)
    return monthly


def compute_failure_reasons(fact_tx: pd.DataFrame, dim_channel: pd.DataFrame) -> pd.DataFrame:
    """Agrupa los motivos de fallo por canal y calcula su participación."""
    failed = fact_tx[fact_tx["is_failed"] == 1].merge(
        dim_channel[["channel_id", "channel_name"]],
        on="channel_id",
        how="left",
    )
    reasons = (
        failed.groupby(["channel_name", "failure_reason"], as_index=False)
        .agg(total_failures=("transaction_id", "count"))
        .sort_values(["channel_name", "total_failures"], ascending=[True, False])
        .reset_index(drop=True)
    )
    total_failed = len(failed) if len(failed) > 0 else 1
    reasons["share_of_all_failures_pct"] = (100.0 * reasons["total_failures"] / total_failed).round(2)
    return reasons


def compute_ticket_summary(fact_tickets: pd.DataFrame) -> pd.DataFrame:
    """Resume volumen, tiempo de resolución y CSAT por categoría PQRS."""
    summary = (
        fact_tickets.groupby("category", as_index=False)
        .agg(
            total_tickets=("ticket_id", "count"),
            avg_resolution_hours=("resolution_hours", "mean"),
            avg_csat=("csat_score", "mean"),
        )
        .sort_values("total_tickets", ascending=False)
        .reset_index(drop=True)
    )
    summary["avg_resolution_hours"] = summary["avg_resolution_hours"].round(1)
    summary["avg_csat"] = summary["avg_csat"].round(2)
    return summary


def compute_hourly_friction(fact_tx: pd.DataFrame) -> pd.DataFrame:
    """Compara fricción (tasa de fallo y latencia) entre hora pico y hora valle."""
    df = fact_tx.copy()
    is_peak = df["hour"].between(11, 13) | df["hour"].between(17, 19)
    df["time_band"] = np.where(is_peak, "Hora Pico", "Hora Valle")
    hourly = (
        df.groupby("time_band", as_index=False)
        .agg(
            total_tx=("transaction_id", "count"),
            failed_tx=("is_failed", "sum"),
            avg_response_ms=("response_time_ms", "mean"),
        )
    )
    hourly["failure_rate_pct"] = (100.0 * hourly["failed_tx"] / hourly["total_tx"]).round(2)
    hourly["avg_response_ms"] = hourly["avg_response_ms"].round(1)
    return hourly


def detect_daily_anomalies(
    fact_tx: pd.DataFrame,
    dim_channel: pd.DataFrame,
    window_days: int = ANOMALY_WINDOW_DAYS,
    k: float = ANOMALY_K,
    min_volume: int = ANOMALY_MIN_VOLUME,
) -> pd.DataFrame:
    """Detecta días anómalos por canal usando media móvil + k*std desplazada 1 día.

    Desplazar la ventana móvil (`shift(1)`) evita que el pico del día actual
    contamine su propia línea base.
    """
    tx = fact_tx.copy()
    tx["date"] = pd.to_datetime(tx["date_key"].astype(str), format="%Y%m%d")

    daily = (
        tx.groupby(["channel_id", "date"], as_index=False)
        .agg(
            total_tx=("transaction_id", "count"),
            failed_tx=("is_failed", "sum"),
            avg_response_ms=("response_time_ms", "mean"),
        )
        .merge(dim_channel[["channel_id", "channel_name"]], on="channel_id", how="left")
        .sort_values(["channel_id", "date"])
        .reset_index(drop=True)
    )
    daily["failure_rate_pct"] = 100.0 * daily["failed_tx"] / daily["total_tx"]

    results: list[pd.DataFrame] = []
    for _, group in daily.groupby("channel_id", sort=False):
        g = group.copy()
        shifted = g["failure_rate_pct"].shift(1)
        g["rolling_mean_pct"] = shifted.rolling(window=window_days, min_periods=5).mean()
        g["rolling_std_pct"] = shifted.rolling(window=window_days, min_periods=5).std(ddof=0)
        # Piso mínimo de std (0.25 pp) para evitar falsas alarmas en canales muy estables
        effective_std = g["rolling_std_pct"].clip(lower=0.25)
        g["upper_limit_pct"] = g["rolling_mean_pct"] + k * effective_std
        g["z_score"] = (g["failure_rate_pct"] - g["rolling_mean_pct"]) / effective_std
        g["is_anomaly"] = (
            (g["total_tx"] >= min_volume)
            & g["upper_limit_pct"].notna()
            & (g["failure_rate_pct"] > g["upper_limit_pct"])
        )
        results.append(g)

    out = pd.concat(results, ignore_index=True)
    for col in ["failure_rate_pct", "rolling_mean_pct", "rolling_std_pct", "upper_limit_pct", "z_score"]:
        out[col] = out[col].round(2)
    out["avg_response_ms"] = out["avg_response_ms"].round(1)
    return out


def compute_all_kpis(tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Ejecuta todos los cálculos de KPIs y detección de anomalías."""
    return {
        "channel_kpis": compute_channel_kpis(
            tables["fact_transactions"], tables["dim_channel"], tables["fact_tickets"]
        ),
        "monthly_kpis": compute_monthly_kpis(
            tables["fact_transactions"], tables["dim_date"]
        ),
        "failure_reasons": compute_failure_reasons(
            tables["fact_transactions"], tables["dim_channel"]
        ),
        "ticket_summary": compute_ticket_summary(tables["fact_tickets"]),
        "hourly_friction": compute_hourly_friction(tables["fact_transactions"]),
        "daily_anomalies": detect_daily_anomalies(
            tables["fact_transactions"], tables["dim_channel"]
        ),
    }
