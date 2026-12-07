"""Generación de gráficos PNG con Matplotlib para el README y análisis visual."""

from __future__ import annotations

from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.config import IMG_DIR, SUCCESS_RATE_TARGET


def _apply_style() -> None:
    """Configura un estilo limpio y legible para todos los gráficos."""
    plt.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": "#D0D7DE",
            "axes.grid": True,
            "grid.color": "#EAECEF",
            "grid.linestyle": "--",
            "grid.linewidth": 0.7,
            "font.size": 10,
        }
    )


def plot_success_rate_by_channel(channel_kpis: pd.DataFrame, output_path: Path) -> None:
    """Gráfico de barras horizontales con la tasa de éxito por canal vs. meta."""
    df = channel_kpis.sort_values("success_rate_pct", ascending=True)
    colors = ["#2EA043" if ok else "#D9534F" for ok in df["meets_target"]]

    fig, ax = plt.subplots(figsize=(9, 4.8))
    bars = ax.barh(df["channel_name"], df["success_rate_pct"], color=colors, height=0.58)
    ax.axvline(
        SUCCESS_RATE_TARGET,
        color="#1F2328",
        linestyle="--",
        linewidth=1.3,
        label=f"Meta ({SUCCESS_RATE_TARGET:.1f}%)",
    )
    ax.set_xlim(94.0, 100.3)
    ax.set_xlabel("Tasa de éxito (%)")
    ax.set_title("Disponibilidad / Tasa de Éxito por Canal Bancario (2025)", fontweight="bold")
    ax.legend(loc="lower right")

    for bar, val in zip(bars, df["success_rate_pct"]):
        ax.text(val + 0.08, bar.get_y() + bar.get_height() / 2, f"{val:.2f}%", va="center", fontsize=9)

    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def plot_failure_trend_anomalies(
    daily_anomalies: pd.DataFrame,
    output_path: Path,
    channel_name: str = "App Móvil",
) -> None:
    """Serie diaria de tasa de fallo para un canal destacando anomalías detectadas."""
    df = daily_anomalies[daily_anomalies["channel_name"] == channel_name].sort_values("date")
    anomalies = df[df["is_anomaly"]]

    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    ax.plot(df["date"], df["failure_rate_pct"], color="#0969DA", linewidth=1.3, label="Tasa de fallo diaria (%)")
    ax.plot(
        df["date"],
        df["upper_limit_pct"],
        color="#BF8700",
        linestyle="--",
        linewidth=1.1,
        label="Límite superior (media móvil + 3σ)",
    )
    if not anomalies.empty:
        ax.scatter(
            anomalies["date"],
            anomalies["failure_rate_pct"],
            color="#CF222E",
            zorder=5,
            s=48,
            label=f"Anomalías detectadas ({len(anomalies)} días)",
        )

    ax.set_ylabel("Tasa de fallo (%)")
    ax.set_xlabel("Fecha")
    ax.set_title(f"Monitoreo Diario y Detección de Anomalías — {channel_name}", fontweight="bold")
    ax.legend(loc="upper left")

    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def plot_response_time_p95(channel_kpis: pd.DataFrame, output_path: Path) -> None:
    """Gráfico comparativo de tiempo de respuesta promedio, P95 y SLA por canal."""
    df = channel_kpis.sort_values("p95_response_ms", ascending=True)
    y = np.arange(len(df))
    height = 0.36

    fig, ax = plt.subplots(figsize=(9.5, 5.0))
    ax.barh(y - height / 2, df["avg_response_ms"], height=height, color="#54AEFF", label="Promedio (ms)")
    ax.barh(y + height / 2, df["p95_response_ms"], height=height, color="#0969DA", label="Percentil 95 (ms)")
    ax.scatter(df["sla_ms"], y, color="#CF222E", marker="|", s=220, linewidths=2.5, zorder=5, label="SLA objetivo (ms)")

    ax.set_yticks(y)
    ax.set_yticklabels(df["channel_name"])
    ax.set_xlabel("Tiempo de respuesta (ms)")
    ax.set_title("Latencia Promedio y P95 por Canal vs. SLA Objetivo", fontweight="bold")
    ax.legend(loc="lower right")

    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def plot_tickets_by_category(ticket_summary: pd.DataFrame, output_path: Path) -> None:
    """Gráfico horizontal de volumen de PQRS por categoría y CSAT promedio."""
    df = ticket_summary.sort_values("total_tickets", ascending=True)

    fig, ax = plt.subplots(figsize=(9.2, 4.6))
    bars = ax.barh(df["category"], df["total_tickets"], color="#6E7781", height=0.55)
    ax.set_xlabel("Total de tickets PQRS")
    ax.set_title("Volumen de Tickets PQRS por Categoría y CSAT Promedio", fontweight="bold")
    ax.set_xlim(0, df["total_tickets"].max() * 1.24)

    for bar, (_, row) in zip(bars, df.iterrows()):
        ax.text(
            bar.get_width() + df["total_tickets"].max() * 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"{int(row['total_tickets']):,}  (CSAT: {row['avg_csat']:.2f}/5)",
            va="center",
            fontsize=9,
        )

    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def generate_charts(kpis: dict[str, pd.DataFrame], img_dir: Path = IMG_DIR) -> dict[str, Path]:
    """Genera los cuatro gráficos PNG del proyecto en `img_dir`."""
    img_dir.mkdir(parents=True, exist_ok=True)
    _apply_style()

    paths = {
        "success_rate": img_dir / "tasa_exito_por_canal.png",
        "anomalies": img_dir / "tendencia_fallos_anomalias.png",
        "response_time": img_dir / "tiempo_respuesta_p95.png",
        "tickets": img_dir / "tickets_por_categoria.png",
    }
    plot_success_rate_by_channel(kpis["channel_kpis"], paths["success_rate"])
    plot_failure_trend_anomalies(kpis["daily_anomalies"], paths["anomalies"])
    plot_response_time_p95(kpis["channel_kpis"], paths["response_time"])
    plot_tickets_by_category(kpis["ticket_summary"], paths["tickets"])
    return paths
