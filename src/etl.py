"""Pipeline ETL: extracción de CSV crudos, limpieza, modelo estrella y carga a BD.

Construye el esquema estrella (dim_date, dim_channel, dim_customer,
fact_transactions, fact_tickets), lo carga en SQLite (o PostgreSQL si se
define DATABASE_URL) y exporta los CSV limpios para Power BI.
"""

from __future__ import annotations

from pathlib import Path
import sqlite3
import pandas as pd

from src.config import OUTPUT_DIR, POWERBI_DATA_DIR, RAW_DIR, get_database_url

SPANISH_MONTHS: dict[int, str] = {
    1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril",
    5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto",
    9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre",
}

SPANISH_DAYS: dict[int, str] = {
    0: "Lunes", 1: "Martes", 2: "Miércoles", 3: "Jueves",
    4: "Viernes", 5: "Sábado", 6: "Domingo",
}


def load_raw_tables(raw_dir: Path = RAW_DIR) -> dict[str, pd.DataFrame]:
    """Carga los cuatro CSV crudos desde `raw_dir`."""
    return {
        "channels": pd.read_csv(raw_dir / "channels.csv"),
        "customers": pd.read_csv(raw_dir / "customers.csv"),
        "transactions": pd.read_csv(raw_dir / "transactions.csv"),
        "tickets": pd.read_csv(raw_dir / "tickets.csv"),
    }


def clean_and_validate(raw: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Limpia tipos, normaliza nulos y valida integridad referencial básica."""
    channels = raw["channels"].drop_duplicates(subset=["channel_id"]).copy()
    customers = raw["customers"].drop_duplicates(subset=["customer_id"]).copy()
    customers["registration_date"] = pd.to_datetime(
        customers["registration_date"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")
    customers = customers.dropna(subset=["registration_date"])

    valid_channels = set(channels["channel_id"])
    valid_customers = set(customers["customer_id"])

    tx = raw["transactions"].drop_duplicates(subset=["transaction_id"]).copy()
    tx["timestamp"] = pd.to_datetime(tx["timestamp"], errors="coerce")
    tx["amount_cop"] = pd.to_numeric(tx["amount_cop"], errors="coerce")
    tx["response_time_ms"] = pd.to_numeric(tx["response_time_ms"], errors="coerce")
    tx["status"] = tx["status"].astype(str).str.strip().str.lower()

    tx = tx.dropna(subset=["timestamp", "amount_cop", "response_time_ms"])
    tx = tx[
        (tx["amount_cop"] >= 0)
        & (tx["response_time_ms"] > 0)
        & (tx["status"].isin(["success", "failed"]))
        & (tx["channel_id"].isin(valid_channels))
        & (tx["customer_id"].isin(valid_customers))
    ].copy()

    # Normaliza motivo de fallo: vacío o NaN pasa a "N/A" en transacciones exitosas
    tx["failure_reason"] = tx["failure_reason"].fillna("").astype(str).str.strip()
    tx.loc[tx["status"] == "success", "failure_reason"] = "N/A"
    tx.loc[(tx["status"] == "failed") & (tx["failure_reason"] == ""), "failure_reason"] = "Sin especificar"
    tx["response_time_ms"] = tx["response_time_ms"].astype(int)

    tickets = raw["tickets"].drop_duplicates(subset=["ticket_id"]).copy()
    tickets["created_at"] = pd.to_datetime(tickets["created_at"], errors="coerce")
    tickets["resolution_hours"] = pd.to_numeric(tickets["resolution_hours"], errors="coerce")
    tickets["csat_score"] = pd.to_numeric(tickets["csat_score"], errors="coerce")
    tickets = tickets.dropna(subset=["created_at", "resolution_hours", "csat_score"])
    tickets = tickets[
        (tickets["resolution_hours"] >= 0)
        & (tickets["csat_score"].between(1, 5))
        & (tickets["channel_id"].isin(valid_channels))
        & (tickets["customer_id"].isin(valid_customers))
    ].copy()
    tickets["csat_score"] = tickets["csat_score"].astype(int)

    return {
        "channels": channels,
        "customers": customers,
        "transactions": tx,
        "tickets": tickets,
    }


def build_dim_date(start_date: pd.Timestamp, end_date: pd.Timestamp) -> pd.DataFrame:
    """Construye la dimensión de calendario entre `start_date` y `end_date`."""
    dates = pd.date_range(start_date.normalize(), end_date.normalize(), freq="D")
    return pd.DataFrame(
        {
            "date_key": dates.strftime("%Y%m%d").astype(int),
            "full_date": dates.strftime("%Y-%m-%d"),
            "year": dates.year,
            "quarter": dates.quarter,
            "month": dates.month,
            "month_name": [SPANISH_MONTHS[m] for m in dates.month],
            "day_of_week": dates.day_of_week,
            "day_name": [SPANISH_DAYS[d] for d in dates.day_of_week],
            "is_weekend": dates.day_of_week >= 5,
            "is_payday": dates.day.isin([15, 30, 31]),
        }
    )


def build_star_schema(cleaned: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Transforma las tablas limpias en un esquema estrella listo para análisis."""
    tx = cleaned["transactions"].copy()
    tickets = cleaned["tickets"].copy()

    min_date = min(tx["timestamp"].min(), tickets["created_at"].min())
    max_date = max(tx["timestamp"].max(), tickets["created_at"].max())
    dim_date = build_dim_date(min_date, max_date)

    tx["date_key"] = tx["timestamp"].dt.strftime("%Y%m%d").astype(int)
    tx["hour"] = tx["timestamp"].dt.hour
    tx["is_failed"] = (tx["status"] == "failed").astype(int)
    tx["timestamp"] = tx["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")

    fact_transactions = tx[
        [
            "transaction_id",
            "date_key",
            "timestamp",
            "hour",
            "customer_id",
            "channel_id",
            "transaction_type",
            "amount_cop",
            "status",
            "is_failed",
            "failure_reason",
            "response_time_ms",
        ]
    ].copy()

    tickets["date_key"] = tickets["created_at"].dt.strftime("%Y%m%d").astype(int)
    tickets["created_at"] = tickets["created_at"].dt.strftime("%Y-%m-%d %H:%M:%S")

    fact_tickets = tickets[
        [
            "ticket_id",
            "date_key",
            "created_at",
            "customer_id",
            "channel_id",
            "category",
            "resolution_hours",
            "csat_score",
        ]
    ].copy()

    return {
        "dim_date": dim_date,
        "dim_channel": cleaned["channels"],
        "dim_customer": cleaned["customers"],
        "fact_transactions": fact_transactions,
        "fact_tickets": fact_tickets,
    }


def load_to_database(tables: dict[str, pd.DataFrame], db_url: str) -> None:
    """Carga todas las tablas del esquema estrella en SQLite o PostgreSQL."""
    load_order = [
        "dim_date",
        "dim_channel",
        "dim_customer",
        "fact_transactions",
        "fact_tickets",
    ]

    if db_url.startswith("sqlite:///"):
        db_path = Path(db_url.removeprefix("sqlite:///"))
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(db_path) as conn:
            for name in load_order:
                tables[name].to_sql(name, con=conn, if_exists="replace", index=False, chunksize=5000)
        return

    from sqlalchemy import create_engine

    engine = create_engine(db_url)
    for name in load_order:
        tables[name].to_sql(name, con=engine, if_exists="replace", index=False, chunksize=5000)


def export_powerbi_csvs(tables: dict[str, pd.DataFrame], output_dir: Path = POWERBI_DATA_DIR) -> None:
    """Exporta las tablas limpias del esquema estrella como CSV para Power BI."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(output_dir / f"{name}.csv", index=False, encoding="utf-8-sig")


def run_etl(
    raw_dir: Path = RAW_DIR,
    db_url: str | None = None,
    powerbi_dir: Path = POWERBI_DATA_DIR,
) -> dict[str, pd.DataFrame]:
    """Ejecuta el flujo ETL completo: Extract -> Transform -> Load & Export."""
    raw = load_raw_tables(raw_dir)
    cleaned = clean_and_validate(raw)
    star_tables = build_star_schema(cleaned)
    load_to_database(star_tables, db_url or get_database_url())
    export_powerbi_csvs(star_tables, powerbi_dir)
    return star_tables


if __name__ == "__main__":
    result = run_etl()
    for table_name, df in result.items():
        print(f"Tabla {table_name}: {len(df):,} filas")
