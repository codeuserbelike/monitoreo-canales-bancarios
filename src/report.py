"""Generación automática del reporte ejecutivo en Excel (openpyxl).

Produce un libro con cinco hojas formateadas, encabezados estilizados,
autoajuste de columnas y formato condicional sobre tasas de éxito y anomalías.
"""

from __future__ import annotations

from pathlib import Path
import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.config import OUTPUT_DIR, SUCCESS_RATE_TARGET

HEADER_FILL = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="1B365D")
SUBTITLE_FONT = Font(name="Calibri", size=10, italic=True, color="57606A")
THIN_BORDER = Border(
    left=Side(style="thin", color="D0D7DE"),
    right=Side(style="thin", color="D0D7DE"),
    top=Side(style="thin", color="D0D7DE"),
    bottom=Side(style="thin", color="D0D7DE"),
)
ALERT_FILL = PatternFill(start_color="FFEBE9", end_color="FFEBE9", fill_type="solid")
ALERT_FONT = Font(color="9A1B24", bold=True)
OK_FILL = PatternFill(start_color="DAFBE1", end_color="DAFBE1", fill_type="solid")
OK_FONT = Font(color="116329", bold=True)


def _write_dataframe_sheet(
    wb: Workbook,
    title: str,
    subtitle: str,
    df: pd.DataFrame,
    sheet_name: str,
    number_formats: dict[str, str] | None = None,
) -> object:
    """Crea una hoja con título, tabla formateada y ancho de columnas ajustado."""
    ws = wb.create_sheet(title=sheet_name)
    ws["A1"] = title
    ws["A1"].font = TITLE_FONT
    ws["A2"] = subtitle
    ws["A2"].font = SUBTITLE_FONT

    start_row = 4
    headers = list(df.columns)
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=start_row, column=col_idx, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER

    formats = number_formats or {}
    for row_offset, row_values in enumerate(df.itertuples(index=False), start=1):
        excel_row = start_row + row_offset
        for col_idx, (col_name, val) in enumerate(zip(headers, row_values), start=1):
            cell = ws.cell(row=excel_row, column=col_idx, value=val)
            cell.border = THIN_BORDER
            if col_name in formats:
                cell.number_format = formats[col_name]

    ws.freeze_panes = f"A{start_row + 1}"
    ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(headers))}{start_row + len(df)}"

    for col_idx, col_name in enumerate(headers, start=1):
        max_len = max(
            [len(str(col_name))] + [len(str(v)) for v in df[col_name].head(100).tolist()]
        )
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 38)

    return ws


def generate_excel_report(
    kpis: dict[str, pd.DataFrame],
    output_path: Path = OUTPUT_DIR / "reporte_monitoreo_canales.xlsx",
) -> Path:
    """Genera el reporte Excel consolidado con formato condicional."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)

    # 1. Resumen Ejecutivo por Canal
    ch_df = kpis["channel_kpis"].rename(
        columns={
            "channel_code": "Código",
            "channel_name": "Canal",
            "channel_type": "Tipo",
            "sla_ms": "SLA (ms)",
            "total_tx": "Transacciones",
            "failed_tx": "Fallidas",
            "success_rate_pct": "Tasa Éxito (%)",
            "failure_rate_pct": "Tasa Fallo (%)",
            "avg_response_ms": "Latencia Prom (ms)",
            "p95_response_ms": "Latencia P95 (ms)",
            "sla_breach_pct": "Fuera SLA (%)",
            "total_tickets": "Tickets PQRS",
            "avg_resolution_hours": "Resolución Prom (h)",
            "avg_csat": "CSAT Prom",
            "meets_target": "Cumple Meta",
        }
    ).drop(columns=["channel_id"])

    ws_exec = _write_dataframe_sheet(
        wb,
        title="Monitoreo de Canales Bancarios — Resumen Ejecutivo",
        subtitle=f"Datos sintéticos (12 meses) | Meta de disponibilidad: {SUCCESS_RATE_TARGET:.1f}%",
        df=ch_df,
        sheet_name="Resumen_Ejecutivo",
        number_formats={
            "Transacciones": "#,##0",
            "Fallidas": "#,##0",
            "Tasa Éxito (%)": "0.00",
            "Tasa Fallo (%)": "0.00",
            "Latencia Prom (ms)": "#,##0.0",
            "Latencia P95 (ms)": "#,##0.0",
            "Fuera SLA (%)": "0.00",
            "Tickets PQRS": "#,##0",
            "Resolución Prom (h)": "0.0",
            "CSAT Prom": "0.00",
        },
    )
    # Formato condicional sobre columna G (Tasa Éxito %)
    last_row = 4 + len(ch_df)
    ws_exec.conditional_formatting.add(
        f"G5:G{last_row}",
        CellIsRule(operator="lessThan", formula=[str(SUCCESS_RATE_TARGET)], fill=ALERT_FILL, font=ALERT_FONT),
    )
    ws_exec.conditional_formatting.add(
        f"G5:G{last_row}",
        CellIsRule(operator="greaterThanOrEqual", formula=[str(SUCCESS_RATE_TARGET)], fill=OK_FILL, font=OK_FONT),
    )

    # 2. Tendencia Mensual
    mo_df = kpis["monthly_kpis"].rename(
        columns={
            "year": "Año",
            "month": "Mes",
            "month_name": "Nombre Mes",
            "total_tx": "Transacciones",
            "failed_tx": "Fallidas",
            "success_rate_pct": "Tasa Éxito (%)",
            "failure_rate_pct": "Tasa Fallo (%)",
            "avg_response_ms": "Latencia Prom (ms)",
            "mom_failure_diff_pp": "Variación MoM (pp)",
        }
    )
    _write_dataframe_sheet(
        wb,
        title="Tendencia Mensual y Variación MoM",
        subtitle="Evolución mensual de volumen, tasa de fallo y diferencia en puntos porcentuales",
        df=mo_df,
        sheet_name="Tendencia_Mensual",
        number_formats={
            "Transacciones": "#,##0",
            "Fallidas": "#,##0",
            "Tasa Éxito (%)": "0.00",
            "Tasa Fallo (%)": "0.00",
            "Latencia Prom (ms)": "#,##0.0",
            "Variación MoM (pp)": "+0.00;-0.00;0.00",
        },
    )

    # 3. Anomalías Detectadas
    anom_only = kpis["daily_anomalies"][kpis["daily_anomalies"]["is_anomaly"]].copy()
    anom_only["date"] = anom_only["date"].dt.strftime("%Y-%m-%d")
    anom_df = anom_only[
        [
            "date",
            "channel_name",
            "total_tx",
            "failed_tx",
            "failure_rate_pct",
            "rolling_mean_pct",
            "upper_limit_pct",
            "z_score",
            "avg_response_ms",
        ]
    ].rename(
        columns={
            "date": "Fecha",
            "channel_name": "Canal",
            "total_tx": "Transacciones",
            "failed_tx": "Fallidas",
            "failure_rate_pct": "Tasa Fallo (%)",
            "rolling_mean_pct": "Media Móvil (%)",
            "upper_limit_pct": "Límite Sup (%)",
            "z_score": "Z-Score",
            "avg_response_ms": "Latencia Prom (ms)",
        }
    )
    ws_anom = _write_dataframe_sheet(
        wb,
        title="Días con Anomalías Detectadas",
        subtitle="Días donde la tasa de fallo superó media móvil (14d) + 3σ",
        df=anom_df,
        sheet_name="Anomalias_Detectadas",
        number_formats={
            "Transacciones": "#,##0",
            "Fallidas": "#,##0",
            "Tasa Fallo (%)": "0.00",
            "Media Móvil (%)": "0.00",
            "Límite Sup (%)": "0.00",
            "Z-Score": "0.00",
            "Latencia Prom (ms)": "#,##0.0",
        },
    )
    if len(anom_df) > 0:
        ws_anom.conditional_formatting.add(
            f"H5:H{4 + len(anom_df)}",
            CellIsRule(operator="greaterThanOrEqual", formula=["5"], fill=ALERT_FILL, font=ALERT_FONT),
        )

    # 4. Motivos de Fallo
    reasons_df = kpis["failure_reasons"].rename(
        columns={
            "channel_name": "Canal",
            "failure_reason": "Motivo de Fallo",
            "total_failures": "Total Fallos",
            "share_of_all_failures_pct": "% del Total de Fallos",
        }
    )
    _write_dataframe_sheet(
        wb,
        title="Desglose de Motivos de Fallo por Canal",
        subtitle="Principales causas técnicas y de negocio que generan fricción",
        df=reasons_df,
        sheet_name="Top_Motivos_Fallo",
        number_formats={"Total Fallos": "#,##0", "% del Total de Fallos": "0.00"},
    )

    # 5. Tickets PQRS
    tk_df = kpis["ticket_summary"].rename(
        columns={
            "category": "Categoría PQRS",
            "total_tickets": "Total Tickets",
            "avg_resolution_hours": "Resolución Prom (h)",
            "avg_csat": "CSAT Prom (1-5)",
        }
    )
    _write_dataframe_sheet(
        wb,
        title="Resumen de Tickets PQRS por Categoría",
        subtitle="Volumen, tiempo promedio de cierre y satisfacción del cliente",
        df=tk_df,
        sheet_name="Tickets_PQRS",
        number_formats={
            "Total Tickets": "#,##0",
            "Resolución Prom (h)": "0.0",
            "CSAT Prom (1-5)": "0.00",
        },
    )

    wb.save(output_path)
    return output_path
