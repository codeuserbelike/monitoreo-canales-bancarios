"""Dashboard interactivo en Streamlit para monitoreo de canales bancarios.

Carga las tablas del esquema estrella desde `powerbi/data/` (con respaldo en
`output/monitoreo.db`) y permite explorar disponibilidad, latencia P95,
detección de anomalías (3σ) y experiencia del cliente (PQRS / CSAT).

Ejecución local:
    streamlit run app/dashboard.py
"""

from __future__ import annotations

import datetime as dt
import sqlite3
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from src.config import OUTPUT_DIR, POWERBI_DATA_DIR, SUCCESS_RATE_TARGET
from src.kpis import (
    compute_channel_kpis,
    compute_failure_reasons,
    compute_ticket_summary,
    detect_daily_anomalies,
)

STAR_TABLES: tuple[str, ...] = (
    "dim_date",
    "dim_channel",
    "dim_customer",
    "fact_transactions",
    "fact_tickets",
)
DEFAULT_P95_SLA_MS: int = 800


def load_star_tables(
    powerbi_dir: Path = POWERBI_DATA_DIR,
    db_path: Path = OUTPUT_DIR / "monitoreo.db",
) -> tuple[dict[str, pd.DataFrame], str]:
    """Carga las 5 tablas del esquema estrella desde CSVs o SQLite.

    Prioriza `powerbi/data/*.csv` (versionado en Git para despliegue inmediato)
    y utiliza `output/monitoreo.db` como respaldo si los CSVs no están presentes.
    """
    csv_paths = {name: powerbi_dir / f"{name}.csv" for name in STAR_TABLES}
    if all(path.exists() for path in csv_paths.values()):
        tables = {name: pd.read_csv(path) for name, path in csv_paths.items()}
        label = powerbi_dir.relative_to(ROOT_DIR).as_posix() if powerbi_dir.is_relative_to(ROOT_DIR) else str(powerbi_dir)
        return tables, f"CSV ({label})"

    if db_path.exists():
        with sqlite3.connect(db_path) as conn:
            tables = {
                name: pd.read_sql_query(f"SELECT * FROM {name}", conn)
                for name in STAR_TABLES
            }
        label = db_path.relative_to(ROOT_DIR).as_posix() if db_path.is_relative_to(ROOT_DIR) else str(db_path)
        return tables, f"SQLite ({label})"

    raise FileNotFoundError(
        "No se encontraron datos en 'powerbi/data/' ni en 'output/monitoreo.db'. "
        "Ejecute el pipeline principal (python main.py) para generarlos."
    )


def filter_tables(
    tables: dict[str, pd.DataFrame],
    start_date: dt.date,
    end_date: dt.date,
    selected_channels: list[str],
) -> dict[str, pd.DataFrame]:
    """Filtra las tablas del esquema estrella por rango de fechas y canales."""
    start_key = int(start_date.strftime("%Y%m%d"))
    end_key = int(end_date.strftime("%Y%m%d"))

    dim_channel = tables["dim_channel"]
    dim_channel_f = dim_channel[dim_channel["channel_name"].isin(selected_channels)].copy()
    valid_channel_ids = set(dim_channel_f["channel_id"])

    dim_date = tables["dim_date"]
    dim_date_f = dim_date[dim_date["date_key"].between(start_key, end_key)].copy()

    fact_tx = tables["fact_transactions"]
    fact_tx_f = fact_tx[
        fact_tx["date_key"].between(start_key, end_key)
        & fact_tx["channel_id"].isin(valid_channel_ids)
    ].copy()

    fact_tickets = tables["fact_tickets"]
    fact_tickets_f = fact_tickets[
        fact_tickets["date_key"].between(start_key, end_key)
        & fact_tickets["channel_id"].isin(valid_channel_ids)
    ].copy()

    return {
        "dim_date": dim_date_f,
        "dim_channel": dim_channel_f,
        "dim_customer": tables["dim_customer"],
        "fact_transactions": fact_tx_f,
        "fact_tickets": fact_tickets_f,
    }


def compute_summary_metrics(
    filtered_tables: dict[str, pd.DataFrame],
    target_pct: float = SUCCESS_RATE_TARGET,
) -> dict:
    """Calcula métricas ejecutivas globales y tablas derivadas sobre los datos filtrados."""
    fact_tx = filtered_tables["fact_transactions"]
    dim_channel = filtered_tables["dim_channel"]
    fact_tickets = filtered_tables["fact_tickets"]

    total_tx = int(len(fact_tx))
    if total_tx == 0:
        empty_df = pd.DataFrame()
        return {
            "total_tx": 0,
            "success_rate_pct": 0.0,
            "p95_response_ms": 0.0,
            "total_tickets": int(len(fact_tickets)),
            "avg_csat": 0.0,
            "anomalies_count": 0,
            "channel_kpis": empty_df,
            "daily_anomalies": empty_df,
            "ticket_summary": empty_df,
            "failure_reasons": empty_df,
        }

    failed_tx = int(fact_tx["is_failed"].sum())
    success_rate_pct = round(100.0 * (1.0 - failed_tx / total_tx), 2)
    p95_response_ms = round(float(np.percentile(fact_tx["response_time_ms"], 95)), 1)

    total_tickets = int(len(fact_tickets))
    avg_csat = round(float(fact_tickets["csat_score"].mean()), 2) if total_tickets > 0 else 0.0

    channel_kpis = compute_channel_kpis(fact_tx, dim_channel, fact_tickets, target_pct=target_pct)
    daily_anomalies = detect_daily_anomalies(fact_tx, dim_channel)
    ticket_summary = compute_ticket_summary(fact_tickets) if total_tickets > 0 else pd.DataFrame(
        columns=["category", "total_tickets", "avg_resolution_hours", "avg_csat"]
    )
    failure_reasons = compute_failure_reasons(fact_tx, dim_channel)
    anomalies_count = int(daily_anomalies["is_anomaly"].sum()) if not daily_anomalies.empty else 0

    return {
        "total_tx": total_tx,
        "success_rate_pct": success_rate_pct,
        "p95_response_ms": p95_response_ms,
        "total_tickets": total_tickets,
        "avg_csat": avg_csat,
        "anomalies_count": anomalies_count,
        "channel_kpis": channel_kpis,
        "daily_anomalies": daily_anomalies,
        "ticket_summary": ticket_summary,
        "failure_reasons": failure_reasons,
    }


@st.cache_data(show_spinner="Cargando datos del modelo estrella...")
def _load_cached_tables() -> tuple[dict[str, pd.DataFrame], str]:
    """Envoltorio con caché de Streamlit para evitar recargas en cada interacción."""
    return load_star_tables()


def _configure_chart_style() -> None:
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


def _plot_success_rate(channel_kpis: pd.DataFrame, target_pct: float) -> plt.Figure:
    _configure_chart_style()
    df = channel_kpis.sort_values("success_rate_pct", ascending=True)
    colors = ["#2EA043" if ok else "#D9534F" for ok in df["meets_target"]]

    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    bars = ax.barh(df["channel_name"], df["success_rate_pct"], color=colors, height=0.58)
    ax.axvline(
        target_pct,
        color="#1F2328",
        linestyle="--",
        linewidth=1.3,
        label=f"Meta SLA ({target_pct:.1f}%)",
    )
    min_val = min(float(df["success_rate_pct"].min()), target_pct)
    ax.set_xlim(max(0.0, min_val - 1.5), 100.6)
    ax.set_xlabel("Tasa de éxito (%)")
    ax.set_title("Tasa de Éxito por Canal vs. Meta SLA", fontweight="bold")
    ax.legend(loc="lower right")

    for bar, val in zip(bars, df["success_rate_pct"]):
        ax.text(val + 0.08, bar.get_y() + bar.get_height() / 2, f"{val:.2f}%", va="center", fontsize=9)

    fig.tight_layout()
    return fig


def _plot_latency_p95(channel_kpis: pd.DataFrame, sla_p95_ms: int) -> plt.Figure:
    _configure_chart_style()
    df = channel_kpis.sort_values("p95_response_ms", ascending=True)
    y = np.arange(len(df))
    height = 0.36

    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    ax.barh(y - height / 2, df["avg_response_ms"], height=height, color="#54AEFF", label="Promedio (ms)")
    ax.barh(y + height / 2, df["p95_response_ms"], height=height, color="#0969DA", label="Percentil 95 (ms)")
    ax.scatter(df["sla_ms"], y, color="#CF222E", marker="|", s=220, linewidths=2.4, zorder=5, label="SLA del canal (ms)")
    ax.axvline(
        sla_p95_ms,
        color="#BF8700",
        linestyle=":",
        linewidth=1.4,
        label=f"Umbral P95 global ({sla_p95_ms:,} ms)",
    )

    ax.set_yticks(y)
    ax.set_yticklabels(df["channel_name"])
    ax.set_xlabel("Tiempo de respuesta (ms)")
    ax.set_title("Latencia Promedio y P95 por Canal", fontweight="bold")
    ax.legend(loc="lower right", fontsize=8.5)

    fig.tight_layout()
    return fig


def _plot_daily_anomalies(daily_anomalies: pd.DataFrame, channel_name: str) -> plt.Figure:
    _configure_chart_style()
    df = daily_anomalies[daily_anomalies["channel_name"] == channel_name].sort_values("date")
    anomalies = df[df["is_anomaly"]]

    fig, ax = plt.subplots(figsize=(10.5, 4.2))
    ax.plot(df["date"], df["failure_rate_pct"], color="#0969DA", linewidth=1.3, label="Tasa de fallo diaria (%)")
    ax.plot(
        df["date"],
        df["upper_limit_pct"],
        color="#BF8700",
        linestyle="--",
        linewidth=1.1,
        label="Límite superior (media móvil 14d + 3σ)",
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
    ax.set_title(f"Tendencia Diaria de Fallos y Anomalías (3σ) — {channel_name}", fontweight="bold")
    ax.legend(loc="upper left")

    fig.tight_layout()
    return fig


def _plot_tickets_by_category(ticket_summary: pd.DataFrame) -> plt.Figure:
    _configure_chart_style()
    df = ticket_summary.sort_values("total_tickets", ascending=True)

    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    bars = ax.barh(df["category"], df["total_tickets"], color="#6E7781", height=0.55)
    ax.set_xlabel("Total de tickets PQRS")
    ax.set_title("Tickets PQRS por Categoría", fontweight="bold")
    max_val = float(df["total_tickets"].max()) if not df.empty else 1.0
    ax.set_xlim(0, max_val * 1.28)

    for bar, (_, row) in zip(bars, df.iterrows()):
        ax.text(
            bar.get_width() + max_val * 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"{int(row['total_tickets']):,} (CSAT: {row['avg_csat']:.2f})",
            va="center",
            fontsize=8.5,
        )

    fig.tight_layout()
    return fig


def _plot_csat_and_resolution_by_channel(channel_kpis: pd.DataFrame) -> plt.Figure:
    _configure_chart_style()
    df = channel_kpis.sort_values("avg_csat", ascending=True)

    fig, ax1 = plt.subplots(figsize=(7.2, 4.2))
    bars = ax1.barh(df["channel_name"], df["avg_csat"], color="#0969DA", height=0.52, label="CSAT promedio (1-5)")
    ax1.set_xlim(0, 5.4)
    ax1.set_xlabel("CSAT promedio (1 - 5)")
    ax1.set_title("CSAT Promedio y Tiempo de Resolución por Canal", fontweight="bold")

    for bar, (_, row) in zip(bars, df.iterrows()):
        ax1.text(
            bar.get_width() + 0.08,
            bar.get_y() + bar.get_height() / 2,
            f"{row['avg_csat']:.2f}/5  |  {row['avg_resolution_hours']:.1f} h",
            va="center",
            fontsize=8.5,
        )

    fig.tight_layout()
    return fig


def main() -> None:
    """Punto de entrada principal de la aplicación Streamlit."""
    st.set_page_config(
        page_title="Monitoreo de Canales Bancarios",
        page_icon="🏦",
        layout="wide",
    )

    st.title("🏦 Monitoreo de Canales Bancarios y Detección de Fricciones")
    st.caption(
        "Banco Atlántico Digital (datos sintéticos reproducibles, SEED = 42) · "
        "Disponibilidad, Latencia P95, Anomalías 3σ y Experiencia del Cliente (PQRS)."
    )

    try:
        tables, data_source = _load_cached_tables()
    except FileNotFoundError as exc:
        st.warning(str(exc))
        if st.button("Generar datos ahora (ejecutar pipeline completo)", type="primary"):
            with st.spinner("Ejecutando pipeline ETL y generación de datos..."):
                from src.pipeline import run_pipeline

                run_pipeline()
                _load_cached_tables.clear()
            st.success("Datos generados correctamente. Recargando dashboard...")
            st.rerun()
        return

    # --- Sidebar: Filtros interactivos -------------------------------------
    st.sidebar.header("Filtros de análisis")

    dim_date = tables["dim_date"]
    min_date = pd.to_datetime(dim_date["full_date"]).min().date()
    max_date = pd.to_datetime(dim_date["full_date"]).max().date()

    date_selection = st.sidebar.date_input(
        "Rango de fechas",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
    if isinstance(date_selection, tuple) and len(date_selection) == 2:
        start_date, end_date = date_selection
    else:
        start_date = end_date = date_selection[0] if isinstance(date_selection, tuple) else date_selection

    all_channels = tables["dim_channel"]["channel_name"].tolist()
    selected_channels = st.sidebar.multiselect(
        "Canales bancarios",
        options=all_channels,
        default=all_channels,
    )

    st.sidebar.divider()
    st.sidebar.subheader("Umbrales SLA")
    target_pct = st.sidebar.slider(
        "Meta de tasa de éxito (%)",
        min_value=90.0,
        max_value=99.9,
        value=float(SUCCESS_RATE_TARGET),
        step=0.1,
        format="%.1f%%",
    )
    sla_p95_ms = st.sidebar.slider(
        "Umbral de latencia P95 (ms)",
        min_value=300,
        max_value=6000,
        value=DEFAULT_P95_SLA_MS,
        step=100,
    )

    st.sidebar.divider()
    st.sidebar.caption(f"Fuente de datos: `{data_source}`")

    if not selected_channels:
        st.info("Seleccione al menos un canal en la barra lateral para visualizar los indicadores.")
        return

    filtered = filter_tables(tables, start_date, end_date, selected_channels)
    metrics = compute_summary_metrics(filtered, target_pct=target_pct)

    if metrics["total_tx"] == 0:
        st.info("No hay transacciones para el rango de fechas y canales seleccionados.")
        return

    # --- Tarjetas KPI principales ------------------------------------------
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total transacciones", f"{metrics['total_tx']:,}")
    c2.metric(
        "Tasa de éxito global",
        f"{metrics['success_rate_pct']:.2f}%",
        delta=f"{metrics['success_rate_pct'] - target_pct:+.2f} pp vs SLA",
    )
    c3.metric(
        "Latencia P95 (ms)",
        f"{metrics['p95_response_ms']:,.1f}",
        delta=f"{metrics['p95_response_ms'] - sla_p95_ms:+,.1f} ms vs umbral",
        delta_color="inverse",
    )
    c4.metric("Tickets PQRS", f"{metrics['total_tickets']:,}")
    c5.metric("CSAT promedio", f"{metrics['avg_csat']:.2f} / 5.0")
    c6.metric("Días anómalos (3σ)", f"{metrics['anomalies_count']}")

    st.divider()

    # --- Pestañas interactivas ---------------------------------------------
    tab1, tab2, tab3 = st.tabs(
        [
            "📊 Disponibilidad y Latencia",
            "📈 Tendencia y Anomalías (3σ)",
            "💬 Experiencia del Cliente (PQRS)",
        ]
    )

    channel_kpis = metrics["channel_kpis"]
    daily_anomalies = metrics["daily_anomalies"]
    ticket_summary = metrics["ticket_summary"]
    failure_reasons = metrics["failure_reasons"]

    with tab1:
        col_left, col_right = st.columns(2)
        with col_left:
            fig_sr = _plot_success_rate(channel_kpis, target_pct)
            st.pyplot(fig_sr)
            plt.close(fig_sr)
        with col_right:
            fig_lat = _plot_latency_p95(channel_kpis, sla_p95_ms)
            st.pyplot(fig_lat)
            plt.close(fig_lat)

        st.subheader("Tabla consolidada de KPIs por canal")
        display_kpis = channel_kpis[
            [
                "channel_name",
                "channel_type",
                "total_tx",
                "failed_tx",
                "success_rate_pct",
                "avg_response_ms",
                "p95_response_ms",
                "sla_ms",
                "sla_breach_pct",
                "meets_target",
                "total_tickets",
                "avg_csat",
            ]
        ].rename(
            columns={
                "channel_name": "Canal",
                "channel_type": "Tipo",
                "total_tx": "Transacciones",
                "failed_tx": "Fallos",
                "success_rate_pct": "Tasa Éxito (%)",
                "avg_response_ms": "Latencia Prom (ms)",
                "p95_response_ms": "Latencia P95 (ms)",
                "sla_ms": "SLA Canal (ms)",
                "sla_breach_pct": "Incumpl. SLA (%)",
                "meets_target": "Cumple Meta",
                "total_tickets": "Tickets PQRS",
                "avg_csat": "CSAT Prom",
            }
        )
        st.dataframe(display_kpis, hide_index=True, width="stretch")

    with tab2:
        available_for_trend = channel_kpis["channel_name"].tolist()
        default_idx = available_for_trend.index("App Móvil") if "App Móvil" in available_for_trend else 0
        focus_channel = st.selectbox(
            "Canal para serie diaria de fallos y control estadístico (3σ)",
            options=available_for_trend,
            index=default_idx,
        )

        fig_anom = _plot_daily_anomalies(daily_anomalies, focus_channel)
        st.pyplot(fig_anom)
        plt.close(fig_anom)

        st.subheader("Días anómalos detectados (todos los canales filtrados)")
        flagged = daily_anomalies[daily_anomalies["is_anomaly"]].sort_values("z_score", ascending=False)
        if flagged.empty:
            st.success("No se detectaron días anómalos bajo los filtros seleccionados.")
        else:
            flagged_display = flagged[
                [
                    "date",
                    "channel_name",
                    "total_tx",
                    "failed_tx",
                    "failure_rate_pct",
                    "rolling_mean_pct",
                    "upper_limit_pct",
                    "z_score",
                ]
            ].copy()
            flagged_display["date"] = flagged_display["date"].dt.strftime("%Y-%m-%d")
            flagged_display = flagged_display.rename(
                columns={
                    "date": "Fecha",
                    "channel_name": "Canal",
                    "total_tx": "Transacciones",
                    "failed_tx": "Fallos",
                    "failure_rate_pct": "Tasa Fallo (%)",
                    "rolling_mean_pct": "Media 14d (%)",
                    "upper_limit_pct": "Límite 3σ (%)",
                    "z_score": "Z-Score",
                }
            )
            st.dataframe(flagged_display, hide_index=True, width="stretch")

        if not failure_reasons.empty:
            with st.expander("Principales motivos de fallo por canal"):
                reasons_display = failure_reasons.rename(
                    columns={
                        "channel_name": "Canal",
                        "failure_reason": "Motivo de fallo",
                        "total_failures": "Total fallos",
                        "share_of_all_failures_pct": "Participación (%)",
                    }
                )
                st.dataframe(reasons_display, hide_index=True, width="stretch")

    with tab3:
        if ticket_summary.empty:
            st.info("No se registran tickets PQRS para el filtro actual.")
        else:
            col_t1, col_t2 = st.columns(2)
            with col_t1:
                fig_cat = _plot_tickets_by_category(ticket_summary)
                st.pyplot(fig_cat)
                plt.close(fig_cat)
            with col_t2:
                fig_csat = _plot_csat_and_resolution_by_channel(channel_kpis)
                st.pyplot(fig_csat)
                plt.close(fig_csat)

            st.subheader("Detalle de PQRS por categoría")
            tickets_display = ticket_summary.rename(
                columns={
                    "category": "Categoría PQRS",
                    "total_tickets": "Total Tickets",
                    "avg_resolution_hours": "Resolución Prom (h)",
                    "avg_csat": "CSAT Promedio (1-5)",
                }
            )
            st.dataframe(tickets_display, hide_index=True, width="stretch")


if __name__ == "__main__":
    main()
