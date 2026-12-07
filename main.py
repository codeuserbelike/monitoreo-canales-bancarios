"""Punto de entrada único para ejecutar todo el proyecto de monitoreo de canales."""

from __future__ import annotations

from src.pipeline import run_pipeline


def main() -> None:
    """Ejecuta el pipeline completo e imprime un resumen ejecutivo en consola."""
    print("Iniciando pipeline de monitoreo de canales bancarios...")
    result = run_pipeline()

    channel_kpis = result["kpis"]["channel_kpis"]
    print("\n=== Resumen de KPIs por Canal ===")
    cols = [
        "channel_name",
        "total_tx",
        "success_rate_pct",
        "avg_response_ms",
        "p95_response_ms",
        "total_tickets",
        "avg_csat",
    ]
    print(channel_kpis[cols].to_string(index=False))

    print(f"\nDías con anomalía detectada: {result['anomalies_count']}")
    print(f"Reporte Excel generado en: {result['excel_path']}")
    print("Gráficos PNG generados en: docs/img/")
    print("CSV limpios para Power BI en: powerbi/data/")


if __name__ == "__main__":
    main()
