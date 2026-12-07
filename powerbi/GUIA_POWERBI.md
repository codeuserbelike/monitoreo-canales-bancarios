# Guía de Construcción en Power BI Desktop

Esta guía explica paso a paso cómo construir el tablero de gestión en **Power BI Desktop** a partir de los CSV limpios exportados automáticamente en `powerbi/data/`.

> **Nota importante:** Power BI Desktop está instalado en este equipo (`C:\Program Files\Microsoft Power BI Desktop\bin\PBIDesktop.exe`), pero el archivo `.pbix` debe construirlo y guardarlo **Orlando manualmente** en Power BI Desktop (por ejemplo como `powerbi/monitoreo_canales.pbix`), ya que el formato `.pbix` es propietario binario.

---

## 1. Importación de datos

1. Ejecuta primero el pipeline en Python para generar los CSV limpios:
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```
2. Abre **Power BI Desktop** y selecciona **Obtener datos → Texto o CSV**.
3. Importa las 5 tablas desde `powerbi/data/`:
   - `dim_date.csv`
   - `dim_channel.csv`
   - `dim_customer.csv`
   - `fact_transactions.csv`
   - `fact_tickets.csv`
4. En **Transformar datos (Power Query)** verifica que:
   - `date_key` sea **Número entero** en todas las tablas.
   - `amount_cop`, `resolution_hours` sean **Número decimal**.
   - `timestamp` y `created_at` sean **Fecha/Hora**.
   - Haz clic en **Cerrar y aplicar**.

---

## 2. Modelo de Datos (Esquema Estrella)

Ve a la vista **Modelo** y verifica/crea las siguientes relaciones (**1 a muchos `1:*`**, dirección de filtro **Única** desde cada dimensión hacia las tablas de hechos):

- `dim_date[date_key]` → `fact_transactions[date_key]`
- `dim_date[date_key]` → `fact_tickets[date_key]`
- `dim_channel[channel_id]` → `fact_transactions[channel_id]`
- `dim_channel[channel_id]` → `fact_tickets[channel_id]`
- `dim_customer[customer_id]` → `fact_transactions[customer_id]`
- `dim_customer[customer_id]` → `fact_tickets[customer_id]`

> **Tip:** Marca `dim_date` como **Tabla de fechas** usando la columna `full_date` (herramientas de tabla → Marcar como tabla de fechas).

---

## 3. Medidas DAX listas para copiar y pegar

Crea una tabla vacía llamada `_Medidas` (Inicio → Especificar datos) y agrega las siguientes medidas:

```dax
Total Transacciones =
COUNTROWS ( fact_transactions )

Transacciones Fallidas =
SUM ( fact_transactions[is_failed] )

Tasa de Fallo (%) =
DIVIDE ( [Transacciones Fallidas], [Total Transacciones], 0 )

Tasa de Éxito (%) =
1 - [Tasa de Fallo (%)]

Meta Disponibilidad =
0.97

Latencia Promedio (ms) =
AVERAGE ( fact_transactions[response_time_ms] )

Latencia P95 (ms) =
PERCENTILEX.INC (
    fact_transactions,
    fact_transactions[response_time_ms],
    0.95
)

% Fuera de SLA =
VAR FueraSLA =
    COUNTROWS (
        FILTER (
            fact_transactions,
            fact_transactions[response_time_ms] > RELATED ( dim_channel[sla_ms] )
        )
    )
RETURN
    DIVIDE ( FueraSLA, [Total Transacciones], 0 )

Tasa Fallo Mes Anterior (%) =
CALCULATE (
    [Tasa de Fallo (%)],
    DATEADD ( dim_date[full_date], -1, MONTH )
)

Variación MoM Fallo (pp) =
VAR Actual = [Tasa de Fallo (%)]
VAR Anterior = [Tasa Fallo Mes Anterior (%)]
RETURN
    IF ( NOT ISBLANK ( Anterior ), ( Actual - Anterior ) * 100 )

Total Tickets PQRS =
COUNTROWS ( fact_tickets )

Resolución Promedio (h) =
AVERAGE ( fact_tickets[resolution_hours] )

CSAT Promedio =
AVERAGE ( fact_tickets[csat_score] )

Tasa PQRS por 1k Tx =
DIVIDE ( [Total Tickets PQRS], [Total Transacciones], 0 ) * 1000
```

---

## 4. Diseño sugerido de Tablero (2 páginas)

### Página 1: Salud de Canales y Tendencia
- **Segmentadores (arriba):** `dim_date[month_name]`, `dim_channel[channel_type]`, `dim_customer[segment]`.
- **Tarjetas KPI:** `Total Transacciones`, `Tasa de Éxito (%)` (con formato condicional verde si ≥ 97%), `Latencia P95 (ms)`, `% Fuera de SLA`.
- **Visual 1 (Barras horizontales):** `Tasa de Éxito (%)` por `dim_channel[channel_name]` con línea constante en `0.97`.
- **Visual 2 (Líneas):** `Tasa de Fallo (%)` por `dim_date[full_date]` con leyenda por canal (permite ver el pico de incidente en septiembre en App Móvil).
- **Visual 3 (Barras agrupadas):** `Latencia Promedio (ms)` y `Latencia P95 (ms)` por canal.

### Página 2: Fricciones, Motivos de Fallo y PQRS
- **Tarjetas KPI:** `Total Tickets PQRS`, `Resolución Promedio (h)`, `CSAT Promedio`, `Tasa PQRS por 1k Tx`.
- **Visual 1 (Barras apiladas / Treemap):** `Transacciones Fallidas` por `fact_transactions[failure_reason]` (excluyendo `"N/A"`).
- **Visual 2 (Matriz):** Canal × Tipo de transacción mostrando `Tasa de Fallo (%)` y `Variación MoM Fallo (pp)`.
- **Visual 3 (Barras + Línea):** `Total Tickets PQRS` (barras) y `CSAT Promedio` (línea) por `fact_tickets[category]`.
- **Visual 4 (Columnas):** `Tasa de Fallo (%)` por `fact_transactions[hour]` para evidenciar congestión en horas pico (11–13h y 17–19h).
