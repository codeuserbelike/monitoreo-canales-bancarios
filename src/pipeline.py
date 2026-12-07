"""Orquestador de punta a punta: generación -> ETL -> KPIs -> gráficos -> reporte."""

from __future__ import annotations

from data.generate_data import generate_all
from src.charts import generate_charts
from src.etl import run_etl
from src.kpis import compute_all_kpis
from src.report import generate_excel_report


def run_pipeline() -> dict:
    """Ejecuta todas las etapas del pipeline y devuelve un resumen de resultados."""
    raw_paths = generate_all()
    tables = run_etl()
    kpis = compute_all_kpis(tables)
    chart_paths = generate_charts(kpis)
    excel_path = generate_excel_report(kpis)

    anomalies_count = int(kpis["daily_anomalies"]["is_anomaly"].sum())
    return {
        "raw_paths": raw_paths,
        "tables": tables,
        "kpis": kpis,
        "chart_paths": chart_paths,
        "excel_path": excel_path,
        "anomalies_count": anomalies_count,
    }


if __name__ == "__main__":
    summary = run_pipeline()
    print("Pipeline completado.")
    print(f"Reporte Excel: {summary['excel_path']}")
    print(f"Anomalías detectadas: {summary['anomalies_count']}")
