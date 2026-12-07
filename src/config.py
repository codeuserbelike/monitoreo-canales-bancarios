"""Configuración central del proyecto: rutas, conexión a base de datos y parámetros.

Tener todo en un solo lugar evita "números mágicos" repartidos por el código
y facilita cambiar, por ejemplo, la base de datos destino o el umbral de anomalías.
"""

from __future__ import annotations

import os
from pathlib import Path

# --- Rutas -----------------------------------------------------------------
ROOT_DIR: Path = Path(__file__).resolve().parent.parent
RAW_DIR: Path = ROOT_DIR / "data" / "raw"          # CSV "crudos" del generador
OUTPUT_DIR: Path = ROOT_DIR / "output"              # Base SQLite y reporte Excel
POWERBI_DATA_DIR: Path = ROOT_DIR / "powerbi" / "data"  # CSV limpios para Power BI
IMG_DIR: Path = ROOT_DIR / "docs" / "img"           # Gráficos PNG del README
SQL_DIR: Path = ROOT_DIR / "sql"

# --- Base de datos ---------------------------------------------------------
# Por defecto SQLite (no requiere instalar nada). Para PostgreSQL basta con
# definir la variable de entorno DATABASE_URL, por ejemplo:
#   postgresql+psycopg2://usuario:clave@localhost:5432/monitoreo
DEFAULT_SQLITE_URL: str = f"sqlite:///{(OUTPUT_DIR / 'monitoreo.db').as_posix()}"


def get_database_url() -> str:
    """Devuelve la cadena de conexión: DATABASE_URL si existe, si no SQLite local."""
    return os.getenv("DATABASE_URL", DEFAULT_SQLITE_URL)


# --- Parámetros de generación de datos -------------------------------------
SEED: int = 42
N_TRANSACTIONS: int = 150_000
N_CUSTOMERS: int = 5_000
START_DATE: str = "2025-01-01"
END_DATE: str = "2025-12-31"

# --- Parámetros de KPIs y anomalías ----------------------------------------
SUCCESS_RATE_TARGET: float = 97.0   # Meta de tasa de éxito (%) usada en reporte y gráficos
ANOMALY_WINDOW_DAYS: int = 14       # Ventana móvil (días) para la media y desviación
ANOMALY_K: float = 3.0              # Número de desviaciones estándar para el límite
ANOMALY_MIN_VOLUME: int = 20        # Ignora días con muy pocas transacciones
