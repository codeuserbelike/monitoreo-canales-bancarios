# Monitoreo de Canales Bancarios y Detección de Fricciones

[![CI](https://github.com/codeuserbelike/monitoreo-canales-bancarios/actions/workflows/ci.yml/badge.svg)](https://github.com/codeuserbelike/monitoreo-canales-bancarios/actions/workflows/ci.yml)

Proyecto de analítica de datos y automatización orientado al monitoreo de **disponibilidad, latencia, fricciones operativas y satisfacción del cliente (CSAT)** en canales bancarios multicanal.

> **Nota sobre los datos:** Todos los datos son **100% sintéticos**, generados de forma reproducible (`SEED = 42`) para una entidad ficticia (*Banco Atlántico Digital*). No se utiliza información real de ninguna institución financiera.

---

## 1. Problema y Solución

En la operación bancaria multicanal, las caídas intermitentes, tiempos de respuesta altos y fallos en pasarelas impactan directamente la experiencia del cliente y disparan el volumen de quejas (PQRS).

Este proyecto implementa un flujo automatizado de punta a punta siguiendo el enfoque **CRISP-DM**:
1. **Generación reproducible** de 150,000 transacciones y tickets PQRS en 12 meses (6 canales: App Móvil, Sucursal Virtual Web, ATM, Corresponsal Bancario, Sucursal Física y Línea Telefónica).
2. **Pipeline ETL en Python** que valida integridad, limpia registros y construye un **Esquema Estrella** en SQLite (con soporte opcional para **PostgreSQL** vía `DATABASE_URL`).
3. **Motor de KPIs y control estadístico** que calcula tasa de éxito, latencia promedio y P95, variación mes a mes (MoM) y detecta anomalías diarias mediante **media móvil (14 días) + 3σ**.
4. **Automatización de entregables**: reporte ejecutivo en **Excel** (`openpyxl` con formato condicional), gráficos PNG y CSVs listos para **Power BI**.

---

## 2. Arquitectura del Pipeline

```mermaid
flowchart LR
    A["data/generate_data.py<br/>(150k Tx + PQRS sintéticos)"] --> B["data/raw/*.csv"]
    B --> C["src/etl.py<br/>(Limpieza + Star Schema)"]
    C --> D["SQLite / PostgreSQL<br/>(sql/schema.sql + kpis.sql)"]
    C --> E["powerbi/data/*.csv<br/>(Modelo Power BI)"]
    D --> F["src/kpis.py<br/>(KPIs + Anomalías 3σ)"]
    F --> G["src/charts.py<br/>(docs/img/*.png)"]
    F --> H["src/report.py<br/>(Excel Automatizado)"]
```

---

## 3. Stack Tecnológico

- **Lenguaje:** Python 3.14 (`pandas`, `numpy`, `matplotlib`, `openpyxl`, `streamlit`, `pytest`)
- **Base de datos y SQL:** SQLite (por defecto), PostgreSQL (`SQLAlchemy` + `psycopg2-binary`), DDL y consultas analíticas con CTEs y funciones de ventana (`LAG`, `ROW_NUMBER`, `PERCENTILE_CONT`)
- **BI, Dashboard y Reportes:** Dashboard interactivo en **Streamlit**, Power BI Desktop (esquema estrella + DAX) y Excel automatizado

---

## 4. Cómo Ejecutarlo

```powershell
# 1. Activar entorno virtual (o usar el ejecutable directo)
.\.venv\Scripts\python.exe main.py

# 2. Ejecutar pruebas unitarias
.\.venv\Scripts\python.exe -m pytest -v
```

Para cargar en **PostgreSQL** en lugar de SQLite:
```powershell
$env:DATABASE_URL="postgresql+psycopg2://usuario:clave@localhost:5432/monitoreo"
.\.venv\Scripts\python.exe main.py
```

### Dashboard interactivo (Streamlit)

El repositorio incluye un dashboard interactivo en `app/dashboard.py` que lee directamente los CSVs del modelo estrella en `powerbi/data/` (con respaldo en `output/monitoreo.db`), por lo que puede lanzarse inmediatamente tras clonar el proyecto:

```powershell
streamlit run app/dashboard.py
```

Permite explorar de forma dinámica:
- **Filtros laterales:** rango de fechas, selección múltiple de canales y umbrales ajustables de SLA (tasa de éxito objetivo y latencia P95).
- **Indicadores ejecutivos:** total de transacciones, tasa de éxito global, latencia P95, tickets PQRS, CSAT promedio y días anómalos detectados (`3σ`).
- **Tres vistas interactivas:** *Disponibilidad y Latencia*, *Tendencia y Anomalías (`3σ`)* (con tabla de días críticos y motivos de fallo) y *Experiencia del Cliente (PQRS)*.

---

## 5. Resultados e Insights Principales

Sobre la simulación de **150,000 transacciones** y **3,219 tickets PQRS** en 2025:

| Canal | Transacciones | Tasa de Éxito | Latencia Prom (ms) | Latencia P95 (ms) | Tickets PQRS | CSAT Prom |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| App Móvil | 56,808 | 97.89% | 502.9 | 907.0 | 923 | 3.62 |
| Sucursal Virtual Web | 36,169 | 98.54% | 598.2 | 1,058.0 | 502 | 3.75 |
| Cajero Automático (ATM) | 24,005 | 96.56% | 1,347.7 | 2,380.6 | 666 | 3.80 |
| Corresponsal Bancario | 16,550 | 95.58% | 1,900.3 | 3,350.5 | 630 | 3.37 |
| Sucursal Física | 8,927 | 99.06% | 2,486.0 | 4,396.4 | 217 | 3.43 |
| Línea Telefónica | 7,541 | 97.16% | 3,114.3 | 5,504.0 | 281 | 3.36 |

### Hallazgos clave
- **Canales bajo la meta del 97.0%:** `Corresponsal Bancario` (95.58%) y `Cajero Automático (ATM)` (96.56%) incumplen el objetivo anual de disponibilidad, concentrando además menor CSAT en Corresponsal (3.37/5).
- **Detección de incidente crítico (44 días anómalos en el año):** El detector estadístico (`media móvil 14d + 3σ`) identificó claramente el pico de fallos en `App Móvil` durante la semana del **15 al 21 de septiembre**, impulsado por `Timeout de pasarela` y `Falla de red / conectividad`.
- **Latencia de cola (P95):** Aunque `App Móvil` tiene un promedio saludable (502.9 ms), su P95 alcanza 907.0 ms, superando el SLA objetivo de 800 ms en el 5% más lento de las operaciones.

### Visualizaciones Generadas

![Tasa de éxito por canal](docs/img/tasa_exito_por_canal.png)

![Tendencia de fallos y anomalías en App Móvil](docs/img/tendencia_fallos_anomalias.png)

![Tiempo de respuesta promedio y P95 por canal](docs/img/tiempo_respuesta_p95.png)

![Tickets PQRS por categoría y CSAT](docs/img/tickets_por_categoria.png)

---

## 6. Estructura del Proyecto

```text
monitoreo-canales-bancarios/
├── app/
│   └── dashboard.py            # Dashboard interactivo en Streamlit
├── data/
│   ├── generate_data.py        # Generador reproducible de datos sintéticos
│   └── raw/                    # CSV crudos (ignorados en git)
├── docs/img/                   # Gráficos PNG generados automáticamente
├── output/                     # BD SQLite y reporte Excel (ignorados en git)
├── powerbi/
│   ├── data/                   # CSV limpios del modelo estrella para Power BI
│   └── GUIA_POWERBI.md         # Paso a paso, relaciones, DAX y diseño de 2 páginas
├── sql/
│   ├── schema.sql              # DDL PostgreSQL (esquema estrella + índices)
│   └── kpis.sql                # Consultas analíticas con CTEs y window functions
├── src/
│   ├── config.py               # Rutas, conexión BD y parámetros globales
│   ├── etl.py                  # Limpieza, validación, Star Schema y carga
│   ├── kpis.py                 # KPIs y detección de anomalías (media móvil + 3σ)
│   ├── charts.py               # Gráficos Matplotlib
│   ├── report.py               # Reporte Excel con formato condicional
│   └── pipeline.py             # Orquestador del flujo completo
├── tests/
│   └── test_pipeline.py        # Pruebas unitarias en pytest
├── GUIA_APRENDIZAJE.md         # Guía de estudio y preguntas de entrevista
├── main.py                     # Punto de entrada único
└── requirements.txt            # Dependencias con versiones fijadas
```

---

## 7. Próximos Pasos

1. Construir el archivo `.pbix` en Power BI Desktop siguiendo [powerbi/GUIA_POWERBI.md](powerbi/GUIA_POWERBI.md).
2. Exponer los KPIs y alertas de anomalías a través de una API REST ligera en **FastAPI**.
3. Configurar ejecución programada (cron / Task Scheduler) con envío automático de alertas cuando `is_anomaly = True`.

