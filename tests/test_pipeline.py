"""Pruebas unitarias para validar limpieza ETL, cálculo de KPIs y anomalías."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd
import pytest

from app.dashboard import compute_summary_metrics, filter_tables, load_star_tables
from src.etl import build_star_schema, clean_and_validate, export_powerbi_csvs, load_to_database
from src.kpis import compute_channel_kpis, compute_monthly_kpis, detect_daily_anomalies


def _sample_raw_data() -> dict[str, pd.DataFrame]:
    """Crea un conjunto mínimo en memoria con filas válidas e inválidas."""
    channels = pd.DataFrame(
        [
            {"channel_id": 1, "channel_code": "APP", "channel_name": "App Móvil", "channel_type": "Digital", "sla_ms": 800},
            {"channel_id": 2, "channel_code": "WEB", "channel_name": "Sucursal Virtual Web", "channel_type": "Digital", "sla_ms": 1000},
        ]
    )
    customers = pd.DataFrame(
        [
            {"customer_id": 10, "segment": "Personas", "city": "Cartagena", "age_group": "18-25", "registration_date": "2024-01-15"},
        ]
    )
    transactions = pd.DataFrame(
        [
            # Válidas
            {"transaction_id": 1, "timestamp": "2025-01-10 10:00:00", "customer_id": 10, "channel_id": 1, "transaction_type": "Transferencia", "amount_cop": 50000, "status": "success", "failure_reason": "", "response_time_ms": 400},
            {"transaction_id": 2, "timestamp": "2025-01-10 11:00:00", "customer_id": 10, "channel_id": 1, "transaction_type": "Pago", "amount_cop": 20000, "status": "failed", "failure_reason": "Timeout de pasarela", "response_time_ms": 1200},
            {"transaction_id": 3, "timestamp": "2025-02-10 12:00:00", "customer_id": 10, "channel_id": 2, "transaction_type": "Consulta", "amount_cop": 0, "status": "success", "failure_reason": None, "response_time_ms": 500},
            # Inválidas (monto negativo y canal inexistente)
            {"transaction_id": 4, "timestamp": "2025-02-10 12:05:00", "customer_id": 10, "channel_id": 1, "transaction_type": "Retiro", "amount_cop": -100, "status": "success", "failure_reason": "", "response_time_ms": 300},
            {"transaction_id": 5, "timestamp": "2025-02-10 12:10:00", "customer_id": 10, "channel_id": 99, "transaction_type": "Retiro", "amount_cop": 1000, "status": "success", "failure_reason": "", "response_time_ms": 300},
        ]
    )
    tickets = pd.DataFrame(
        [
            {"ticket_id": 1, "created_at": "2025-01-10 11:30:00", "customer_id": 10, "channel_id": 1, "category": "Falla en transferencia", "resolution_hours": 5.0, "csat_score": 4},
            # Inválido (CSAT fuera de rango 1-5)
            {"ticket_id": 2, "created_at": "2025-01-10 12:30:00", "customer_id": 10, "channel_id": 1, "category": "Cobro no reconocido", "resolution_hours": 3.0, "csat_score": 9},
        ]
    )
    return {
        "channels": channels,
        "customers": customers,
        "transactions": transactions,
        "tickets": tickets,
    }


def test_clean_and_star_schema_filters_invalid_rows() -> None:
    """Verifica que la limpieza descarte registros inválidos y construya el modelo estrella."""
    cleaned = clean_and_validate(_sample_raw_data())
    assert len(cleaned["transactions"]) == 3
    assert len(cleaned["tickets"]) == 1

    star = build_star_schema(cleaned)
    assert set(star.keys()) == {"dim_date", "dim_channel", "dim_customer", "fact_transactions", "fact_tickets"}
    assert star["fact_transactions"].loc[star["fact_transactions"]["status"] == "success", "failure_reason"].eq("N/A").all()


def test_compute_channel_and_monthly_kpis() -> None:
    """Comprueba exactitud de tasa de éxito, P95 y variación MoM."""
    star = build_star_schema(clean_and_validate(_sample_raw_data()))
    ch_kpis = compute_channel_kpis(star["fact_transactions"], star["dim_channel"], star["fact_tickets"], target_pct=97.0)

    app_row = ch_kpis[ch_kpis["channel_code"] == "APP"].iloc[0]
    assert app_row["total_tx"] == 2
    assert app_row["failed_tx"] == 1
    assert app_row["success_rate_pct"] == pytest.approx(50.0)
    assert app_row["sla_breach_pct"] == pytest.approx(50.0)
    assert bool(app_row["meets_target"]) is False

    monthly = compute_monthly_kpis(star["fact_transactions"], star["dim_date"])
    assert len(monthly) == 2
    assert pd.isna(monthly.iloc[0]["mom_failure_diff_pp"])
    assert monthly.iloc[1]["mom_failure_diff_pp"] == pytest.approx(-50.0)


def test_detect_daily_anomalies_flags_spike() -> None:
    """Verifica que un pico aislado tras una línea base estable sea marcado como anomalía."""
    dim_channel = pd.DataFrame(
        [{"channel_id": 1, "channel_code": "APP", "channel_name": "App Móvil", "channel_type": "Digital", "sla_ms": 800}]
    )
    dates = pd.date_range("2025-03-01", periods=15, freq="D")
    rows = []
    tx_id = 1
    for i, d in enumerate(dates):
        date_key = int(d.strftime("%Y%m%d"))
        # 14 días normales (~2% fallo), día 15 con pico (30% fallo)
        n_fail = 15 if i == 14 else 1
        for j in range(50):
            rows.append(
                {
                    "transaction_id": tx_id,
                    "date_key": date_key,
                    "channel_id": 1,
                    "is_failed": 1 if j < n_fail else 0,
                    "response_time_ms": 400,
                }
            )
            tx_id += 1

    fact_tx = pd.DataFrame(rows)
    anomalies = detect_daily_anomalies(fact_tx, dim_channel, window_days=14, k=3.0, min_volume=20)
    flagged = anomalies[anomalies["is_anomaly"]]
    assert len(flagged) == 1
    assert flagged.iloc[0]["date"] == pd.Timestamp("2025-03-15")


def test_dashboard_data_loading_and_metrics(tmp_path: Path) -> None:
    """Valida carga del dashboard (CSV y respaldo SQLite), filtros y KPIs resumen."""
    star = build_star_schema(clean_and_validate(_sample_raw_data()))

    csv_dir = tmp_path / "powerbi_data"
    export_powerbi_csvs(star, output_dir=csv_dir)
    loaded_csv, source_csv = load_star_tables(powerbi_dir=csv_dir, db_path=tmp_path / "missing.db")
    assert set(loaded_csv.keys()) == set(star.keys())
    assert "CSV" in source_csv

    db_path = tmp_path / "monitoreo.db"
    load_to_database(star, f"sqlite:///{db_path.as_posix()}")
    loaded_db, source_db = load_star_tables(powerbi_dir=tmp_path / "empty_csvs", db_path=db_path)
    assert set(loaded_db.keys()) == set(star.keys())
    assert "SQLite" in source_db

    filtered = filter_tables(
        loaded_csv,
        start_date=dt.date(2025, 1, 1),
        end_date=dt.date(2025, 1, 31),
        selected_channels=["App Móvil"],
    )
    metrics = compute_summary_metrics(filtered, target_pct=97.0)
    assert metrics["total_tx"] == 2
    assert metrics["success_rate_pct"] == pytest.approx(50.0)
    assert metrics["total_tickets"] == 1
    assert metrics["avg_csat"] == pytest.approx(4.0)
    assert len(metrics["channel_kpis"]) == 1
