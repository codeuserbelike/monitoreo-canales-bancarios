"""Generador reproducible de datos sintéticos para monitoreo de canales bancarios.

Simula 12 meses de operación de un banco ficticio ("Banco Atlántico Digital") con
transacciones multicanal y tickets PQRS. No utiliza datos reales de ninguna entidad.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

from src.config import (
    END_DATE,
    N_CUSTOMERS,
    N_TRANSACTIONS,
    RAW_DIR,
    SEED,
    START_DATE,
)

# Catálogo fijo de canales con peso de tráfico, tasa base de fallo y SLA (ms)
CHANNELS_CATALOG: list[dict] = [
    {
        "channel_id": 1,
        "channel_code": "APP",
        "channel_name": "App Móvil",
        "channel_type": "Digital",
        "sla_ms": 800,
        "traffic_weight": 0.38,
        "base_fail_rate": 0.018,
        "base_ms": 420.0,
    },
    {
        "channel_id": 2,
        "channel_code": "WEB",
        "channel_name": "Sucursal Virtual Web",
        "channel_type": "Digital",
        "sla_ms": 1000,
        "traffic_weight": 0.24,
        "base_fail_rate": 0.015,
        "base_ms": 510.0,
    },
    {
        "channel_id": 3,
        "channel_code": "ATM",
        "channel_name": "Cajero Automático (ATM)",
        "channel_type": "Físico",
        "sla_ms": 1800,
        "traffic_weight": 0.16,
        "base_fail_rate": 0.032,
        "base_ms": 1150.0,
    },
    {
        "channel_id": 4,
        "channel_code": "COR",
        "channel_name": "Corresponsal Bancario",
        "channel_type": "Físico",
        "sla_ms": 2500,
        "traffic_weight": 0.11,
        "base_fail_rate": 0.038,
        "base_ms": 1620.0,
    },
    {
        "channel_id": 5,
        "channel_code": "SUC",
        "channel_name": "Sucursal Física",
        "channel_type": "Físico",
        "sla_ms": 3500,
        "traffic_weight": 0.06,
        "base_fail_rate": 0.010,
        "base_ms": 2100.0,
    },
    {
        "channel_id": 6,
        "channel_code": "TEL",
        "channel_name": "Línea Telefónica",
        "channel_type": "Asistido",
        "sla_ms": 4000,
        "traffic_weight": 0.05,
        "base_fail_rate": 0.025,
        "base_ms": 2650.0,
    },
]

FAILURE_REASONS: list[str] = [
    "Timeout de pasarela",
    "Falla de red / conectividad",
    "Error de autenticación",
    "Fondos insuficientes",
    "Límite diario excedido",
    "Mantenimiento programado",
]

TRANSACTION_TYPES: list[str] = [
    "Transferencia",
    "Pago de servicios",
    "Consulta de saldo",
    "Retiro",
    "Pago de tarjeta",
]

TICKET_CATEGORIES: list[str] = [
    "Lentitud / caída de canal",
    "Falla en transferencia",
    "Cobro no reconocido",
    "Bloqueo de acceso",
    "Retiro no dispensado",
]


def build_channels_df() -> pd.DataFrame:
    """Construye el catálogo maestro de canales."""
    cols = ["channel_id", "channel_code", "channel_name", "channel_type", "sla_ms"]
    return pd.DataFrame(CHANNELS_CATALOG)[cols]


def generate_customers(rng: np.random.Generator, n_customers: int) -> pd.DataFrame:
    """Genera clientes sintéticos con segmento, ciudad y rango de edad."""
    segments = rng.choice(
        ["Personas", "Pymes", "Preferente"],
        size=n_customers,
        p=[0.74, 0.16, 0.10],
    )
    cities = rng.choice(
        ["Bogotá", "Medellín", "Cali", "Barranquilla", "Cartagena", "Bucaramanga"],
        size=n_customers,
        p=[0.32, 0.22, 0.15, 0.12, 0.10, 0.09],
    )
    age_groups = rng.choice(
        ["18-25", "26-35", "36-50", "51+"],
        size=n_customers,
        p=[0.22, 0.36, 0.28, 0.14],
    )
    reg_offsets = rng.integers(30, 1800, size=n_customers)
    reg_dates = (pd.Timestamp(START_DATE) - pd.to_timedelta(reg_offsets, unit="D")).strftime("%Y-%m-%d")

    return pd.DataFrame(
        {
            "customer_id": np.arange(1, n_customers + 1),
            "segment": segments,
            "city": cities,
            "age_group": age_groups,
            "registration_date": reg_dates,
        }
    )


def _sample_timestamps(rng: np.random.Generator, n_rows: int) -> pd.DatetimeIndex:
    """Muestrea timestamps con mayor carga en horas pico y días de quincena."""
    all_days = pd.date_range(START_DATE, END_DATE, freq="D")
    day_weights = np.ones(len(all_days), dtype=float)
    # Quincenas (15 y 30/31) y viernes tienen mayor transaccionalidad
    is_payday = all_days.day.isin([15, 30, 31])
    is_friday = all_days.day_of_week == 4
    is_sunday = all_days.day_of_week == 6
    day_weights[is_payday] *= 1.45
    day_weights[is_friday] *= 1.20
    day_weights[is_sunday] *= 0.72
    day_probs = day_weights / day_weights.sum()

    chosen_days = rng.choice(all_days, size=n_rows, p=day_probs)

    # Distribución horaria realista (picos al mediodía y final de la tarde)
    hour_weights = np.array(
        [
            0.008, 0.005, 0.004, 0.004, 0.006, 0.012,
            0.025, 0.045, 0.065, 0.075, 0.082, 0.085,
            0.080, 0.065, 0.062, 0.068, 0.075, 0.078,
            0.065, 0.048, 0.032, 0.022, 0.016, 0.012,
        ]
    )
    hour_probs = hour_weights / hour_weights.sum()
    hours = rng.choice(np.arange(24), size=n_rows, p=hour_probs)
    minutes = rng.integers(0, 60, size=n_rows)
    seconds = rng.integers(0, 60, size=n_rows)

    return pd.to_datetime(chosen_days) + pd.to_timedelta(hours, unit="h") + pd.to_timedelta(minutes, unit="m") + pd.to_timedelta(seconds, unit="s")


def generate_transactions(
    rng: np.random.Generator,
    n_transactions: int,
    n_customers: int,
) -> pd.DataFrame:
    """Genera transacciones sintéticas con incidentes y fricciones realistas."""
    timestamps = _sample_timestamps(rng, n_transactions)
    channel_ids = np.array([c["channel_id"] for c in CHANNELS_CATALOG])
    channel_weights = np.array([c["traffic_weight"] for c in CHANNELS_CATALOG])
    chosen_channels = rng.choice(channel_ids, size=n_transactions, p=channel_weights)
    chosen_customers = rng.integers(1, n_customers + 1, size=n_transactions)

    tx_types = rng.choice(
        TRANSACTION_TYPES,
        size=n_transactions,
        p=[0.34, 0.25, 0.18, 0.13, 0.10],
    )

    # Monto en COP según tipo de transacción (Consulta = 0)
    amounts = np.round(rng.lognormal(mean=11.7, sigma=0.95, size=n_transactions), -2)
    amounts = np.clip(amounts, 10_000, 15_000_000)
    amounts[tx_types == "Consulta de saldo"] = 0.0

    # Probabilidad base de fallo por canal
    base_fail_map = {c["channel_id"]: c["base_fail_rate"] for c in CHANNELS_CATALOG}
    base_ms_map = {c["channel_id"]: c["base_ms"] for c in CHANNELS_CATALOG}

    fail_probs = np.array([base_fail_map[cid] for cid in chosen_channels], dtype=float)
    response_ms = np.array([base_ms_map[cid] for cid in chosen_channels], dtype=float)

    # Fricción 1: congestión en horas pico (11-13h y 17-19h)
    hours = timestamps.hour
    peak_mask = ((hours >= 11) & (hours <= 13)) | ((hours >= 17) & (hours <= 19))
    fail_probs[peak_mask] *= 1.25
    response_ms[peak_mask] *= 1.22

    # Fricción 2: incidente crítico en App Móvil (15 al 21 de septiembre de 2025)
    dates = timestamps.normalize()
    app_incident = (
        (chosen_channels == 1)
        & (dates >= pd.Timestamp("2025-09-15"))
        & (dates <= pd.Timestamp("2025-09-21"))
    )
    fail_probs[app_incident] = 0.135
    response_ms[app_incident] *= 2.15

    # Fricción 3: incidente de red en Corresponsal Bancario (10 al 12 de mayo de 2025)
    cor_incident = (
        (chosen_channels == 4)
        & (dates >= pd.Timestamp("2025-05-10"))
        & (dates <= pd.Timestamp("2025-05-12"))
    )
    fail_probs[cor_incident] = 0.115
    response_ms[cor_incident] *= 1.65

    # Ruido lognormal para tiempos de respuesta realistas (cola derecha -> P95 alto)
    response_ms = response_ms * rng.lognormal(mean=0.0, sigma=0.38, size=n_transactions)
    response_ms = np.round(np.clip(response_ms, 80, 12_000)).astype(int)

    is_failed = rng.random(size=n_transactions) < np.clip(fail_probs, 0.0, 0.95)
    status = np.where(is_failed, "failed", "success")

    # Motivo de fallo (solo cuando falla; durante incidentes predominan fallas técnicas)
    failure_reasons = np.full(n_transactions, "", dtype=object)
    n_failed = int(is_failed.sum())
    general_reasons = rng.choice(
        FAILURE_REASONS,
        size=n_failed,
        p=[0.28, 0.22, 0.16, 0.16, 0.10, 0.08],
    )
    failure_reasons[is_failed] = general_reasons

    incident_failed = is_failed & (app_incident | cor_incident)
    n_inc = int(incident_failed.sum())
    if n_inc > 0:
        failure_reasons[incident_failed] = rng.choice(
            ["Timeout de pasarela", "Falla de red / conectividad"],
            size=n_inc,
            p=[0.60, 0.40],
        )

    df = pd.DataFrame(
        {
            "transaction_id": np.arange(1, n_transactions + 1),
            "timestamp": timestamps.strftime("%Y-%m-%d %H:%M:%S"),
            "customer_id": chosen_customers,
            "channel_id": chosen_channels,
            "transaction_type": tx_types,
            "amount_cop": amounts,
            "status": status,
            "failure_reason": failure_reasons,
            "response_time_ms": response_ms,
        }
    )
    return df.sort_values("timestamp").reset_index(drop=True)


def generate_tickets(
    rng: np.random.Generator,
    transactions_df: pd.DataFrame,
) -> pd.DataFrame:
    """Genera tickets PQRS correlacionados con transacciones fallidas e incidentes."""
    failed_tx = transactions_df[transactions_df["status"] == "failed"]
    # ~65% de los tickets nacen de transacciones fallidas; el resto son consultas/reclamos generales
    sample_failed = failed_tx.sample(frac=0.62, random_state=SEED)
    n_general = int(len(sample_failed) * 0.45)

    failed_timestamps = pd.to_datetime(sample_failed["timestamp"]) + pd.to_timedelta(
        rng.integers(5, 240, size=len(sample_failed)), unit="m"
    )
    general_timestamps = pd.to_datetime(
        rng.choice(transactions_df["timestamp"].values, size=n_general)
    ) + pd.to_timedelta(rng.integers(10, 360, size=n_general), unit="m")

    all_ts = pd.concat(
        [pd.Series(failed_timestamps.values), pd.Series(general_timestamps.values)],
        ignore_index=True,
    )
    all_customers = np.concatenate(
        [
            sample_failed["customer_id"].values,
            rng.integers(1, transactions_df["customer_id"].max() + 1, size=n_general),
        ]
    )
    all_channels = np.concatenate(
        [
            sample_failed["channel_id"].values,
            rng.choice([c["channel_id"] for c in CHANNELS_CATALOG], size=n_general),
        ]
    )

    n_total = len(all_ts)
    categories = rng.choice(
        TICKET_CATEGORIES,
        size=n_total,
        p=[0.32, 0.26, 0.16, 0.15, 0.11],
    )

    # Tiempo de resolución en horas (Línea Telefónica y Sucursal tardan más en cerrar)
    base_res = np.where(np.isin(all_channels, [4, 5, 6]), 18.0, 9.5)
    resolution_hours = np.round(
        np.clip(base_res * rng.lognormal(0.0, 0.55, size=n_total), 0.5, 96.0),
        1,
    )

    # CSAT (1 a 5): menor cuando la resolución tarda más o durante la semana de incidente
    is_sep_incident = (
        (all_channels == 1)
        & (all_ts >= pd.Timestamp("2025-09-15"))
        & (all_ts <= pd.Timestamp("2025-09-22"))
    )
    raw_csat = 4.2 - 0.04 * resolution_hours + rng.normal(0.0, 0.7, size=n_total)
    raw_csat[is_sep_incident] -= 0.9
    csat_score = np.clip(np.round(raw_csat), 1, 5).astype(int)

    tickets = pd.DataFrame(
        {
            "ticket_id": np.arange(1, n_total + 1),
            "created_at": pd.to_datetime(all_ts).dt.strftime("%Y-%m-%d %H:%M:%S"),
            "customer_id": all_customers,
            "channel_id": all_channels,
            "category": categories,
            "resolution_hours": resolution_hours,
            "csat_score": csat_score,
        }
    )
    return tickets.sort_values("created_at").reset_index(drop=True)


def generate_all(output_dir: Path = RAW_DIR, seed: int = SEED) -> dict[str, Path]:
    """Genera todos los CSV crudos de manera reproducible y devuelve sus rutas."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    channels_df = build_channels_df()
    customers_df = generate_customers(rng, N_CUSTOMERS)
    transactions_df = generate_transactions(rng, N_TRANSACTIONS, N_CUSTOMERS)
    tickets_df = generate_tickets(rng, transactions_df)

    paths = {
        "channels": output_dir / "channels.csv",
        "customers": output_dir / "customers.csv",
        "transactions": output_dir / "transactions.csv",
        "tickets": output_dir / "tickets.csv",
    }
    channels_df.to_csv(paths["channels"], index=False)
    customers_df.to_csv(paths["customers"], index=False)
    transactions_df.to_csv(paths["transactions"], index=False)
    tickets_df.to_csv(paths["tickets"], index=False)
    return paths


if __name__ == "__main__":
    generated = generate_all()
    for name, path in generated.items():
        print(f"Generado {name}: {path}")
