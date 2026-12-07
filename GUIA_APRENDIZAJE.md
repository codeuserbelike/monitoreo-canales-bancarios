# Guía de Aprendizaje y Preparación de Entrevista

Esta guía te explica cómo funciona cada pieza del proyecto `monitoreo-canales-bancarios`, cómo modificarlo y cómo defenderlo en una entrevista técnica (por ejemplo, para la práctica en Bancolombia).

---

## 1. Mapa del Proyecto (Archivo por Archivo)

| Archivo | Qué hace | Concepto clave |
| :--- | :--- | :--- |
| `src/config.py` | Centraliza rutas, cadena de conexión (`DATABASE_URL` o SQLite), semilla (`SEED=42`), volumen y umbrales (`SUCCESS_RATE_TARGET`, `ANOMALY_WINDOW_DAYS`, `ANOMALY_K`). | Evita "números mágicos" y facilita cambiar de SQLite a PostgreSQL sin tocar el código. |
| `data/generate_data.py` | Genera 150,000 transacciones sintéticas en 12 meses (6 canales), 5,000 clientes y ~5,000 tickets PQRS. Inyecta horas pico, quincenas y dos incidentes reales simulados (App Móvil en septiembre y Corresponsal en mayo). | Datos reproducibles con `np.random.default_rng(SEED)` y patrones realistas de fricción. |
| `src/etl.py` | Lee los CSV crudos, limpia tipos/nulos, valida integridad referencial, construye el esquema estrella (`dim_date`, `dim_channel`, `dim_customer`, `fact_transactions`, `fact_tickets`), carga a SQLite/PostgreSQL y exporta CSVs a `powerbi/data/`. | ETL + Modelado dimensional (Star Schema). |
| `sql/schema.sql` | DDL compatible con PostgreSQL (claves primarias, foráneas, `CHECK` e índices). | Diseño relacional y optimización de consultas analíticas. |
| `sql/kpis.sql` | Consultas de negocio en SQL usando CTEs (`WITH`), funciones de ventana (`LAG`, `ROW_NUMBER`) y percentiles (`PERCENTILE_CONT`). | SQL analítico avanzado. |
| `src/kpis.py` | Calcula KPIs por canal, tendencia mensual con variación MoM, motivos de fallo, resumen PQRS, fricción horaria y detección diaria de anomalías. | Control estadístico de procesos (media móvil + $k\sigma$). |
| `src/charts.py` | Genera 4 gráficos PNG en `docs/img/` con `matplotlib`. | Storytelling visual para reportes y README. |
| `src/report.py` | Crea `output/reporte_monitoreo_canales.xlsx` con 5 hojas, filtros, formatos numéricos y formato condicional usando `openpyxl`. | Automatización de reportes en Excel. |
| `src/pipeline.py` y `main.py` | Orquesta todo el flujo: generar → ETL → KPIs → gráficos → Excel. | Automatización de punta a punta con un solo comando. |
| `tests/test_pipeline.py` | Pruebas unitarias en `pytest` sobre limpieza, cálculo exacto de KPIs y detección de anomalías. | Calidad y confiabilidad del código. |

---

## 2. Conceptos Clave Explicados Simple

### ¿Por qué un Esquema Estrella (Star Schema)?
En lugar de tener una sola tabla gigante con datos repetidos del cliente y del canal en cada transacción, separamos:
- **Tablas de Hechos (`fact_transactions`, `fact_tickets`)**: guardan eventos numéricos y marcas de tiempo (qué pasó, cuándo, cuánto tardó, si falló).
- **Tablas de Dimensiones (`dim_date`, `dim_channel`, `dim_customer`)**: guardan el contexto descriptivo (nombre del canal, SLA, ciudad del cliente, si es quincena o fin de semana).
Esto hace que **Power BI** y **SQL** filtren mucho más rápido y sin ambigüedades.

### ¿Cómo funciona la detección de anomalías?
Para cada canal y cada día calculamos la **tasa de fallo diaria**. Luego comparamos el día actual contra una línea base construida con los **14 días anteriores** (`shift(1)` + `rolling(14)`):
- Calculamos la media móvil ($\mu$) y desviación estándar móvil ($\sigma$).
- Definimos el límite superior de control como $\mu + 3\sigma$ (con un piso mínimo de $\sigma = 0.25$ pp para no disparar falsas alarmas en canales casi sin fallos).
- Si el volumen del día es $\ge 20$ transacciones y la tasa de fallo supera $\mu + 3\sigma$, se marca como **anomalía** (`is_anomaly = True`).
- **Detalle importante:** usamos `shift(1)` para que el pico de hoy **no contamine** su propia línea base.

### ¿Por qué medir P95 además del promedio?
El promedio oculta las colas largas: un canal puede tener promedio de 450 ms, pero si el 5% más lento tarda más de 1,800 ms, miles de usuarios sienten la aplicación lenta. El **Percentil 95 (P95)** muestra el tiempo máximo que experimenta el 95% de las transacciones.

---

## 3. Cómo ejecutar y modificar parámetros

```powershell
# Ejecutar todo el pipeline (genera datos, BD, CSVs, gráficos y Excel)
.\.venv\Scripts\python.exe main.py

# Ejecutar pruebas unitarias
.\.venv\Scripts\python.exe -m pytest -v

# Usar PostgreSQL en lugar de SQLite (opcional)
$env:DATABASE_URL="postgresql+psycopg2://usuario:clave@localhost:5432/monitoreo"
.\.venv\Scripts\python.exe main.py
```

Puedes ajustar fácilmente en `src/config.py`:
- `N_TRANSACTIONS`: cantidad de transacciones simuladas (por defecto `150_000`).
- `SUCCESS_RATE_TARGET`: meta de disponibilidad (por defecto `97.0` %).
- `ANOMALY_WINDOW_DAYS` y `ANOMALY_K`: sensibilidad del detector de anomalías.

---

## 4. Preguntas Probables de Entrevista y Respuestas Sugeridas

1. **¿Cómo estructuraste el proyecto siguiendo CRISP-DM?**
   *Respuesta:* "Partí de entender el negocio (monitorear disponibilidad, latencia y fricciones por canal que afectan al cliente). Luego simulé y exploré los datos (`generate_data.py`), preparé y validé un esquema estrella (`etl.py`), modelé indicadores y control estadístico de anomalías (`kpis.py`), evalué los resultados con pruebas unitarias (`pytest`) y los automaticé en Excel, gráficos y un modelo listo para Power BI (`report.py`, `GUIA_POWERBI.md`)."

2. **¿Por qué usaste un modelo estrella en vez de una tabla plana?**
   *Respuesta:* "Para evitar redundancia, facilitar el mantenimiento y optimizar tanto SQL como Power BI. Con dimensiones conformadas (`dim_date`, `dim_channel`, `dim_customer`) puedo cruzar transacciones y tickets PQRS por el mismo canal o fecha sin duplicar registros."

3. **¿Cómo garantizas la calidad de los datos en el ETL?**
   *Respuesta:* "En `clean_and_validate()` elimino duplicados por clave primaria, convierto fechas y montos con `errors='coerce'`, descarto montos negativos o latencias no positivas, valido integridad referencial contra `channel_id` y `customer_id` válidos, y normalizo `failure_reason` para que las exitosas tengan `'N/A'`."

4. **¿Qué hace `LAG()` y `ROW_NUMBER()` en tus consultas SQL?**
   *Respuesta:* "`LAG()` me permite comparar la tasa de fallo de cada mes contra el mes inmediatamente anterior para calcular la variación MoM en puntos porcentuales sin hacer self-joins. `ROW_NUMBER() OVER (PARTITION BY channel_name ORDER BY COUNT(*) DESC)` rankea los motivos de fallo dentro de cada canal para extraer el Top 3."

5. **¿Por qué desplazaste la ventana móvil con `shift(1)` en la detección de anomalías?**
   *Respuesta:* "Si incluyo el día actual dentro de su propia media y desviación estándar móvil, un pico muy grande infla el umbral y podría ocultarse a sí mismo. Con `shift(1)` evalúo el día actual exclusivamente contra los 14 días previos."

6. **¿Qué fricción concreta encontró tu análisis y cómo se traduce en acción de negocio?**
   *Respuesta:* "El análisis detectó un incidente crítico en `App Móvil` del 15 al 21 de septiembre con picos de `Timeout de pasarela` y `Falla de red / conectividad`, acompañado de mayor latencia P95 y caída del CSAT en PQRS. En operación real, esto dispara alertas tempranas hacia infraestructura/pasarelas y prioriza atención proactiva a clientes afectados."

7. **¿Cómo pasarías este proyecto de SQLite local a un entorno productivo en PostgreSQL?**
   *Respuesta:* "El proyecto ya está preparado: `src/config.py` lee la variable de entorno `DATABASE_URL` y `src/etl.py` usa SQLAlchemy para cargar a PostgreSQL, además de incluir `sql/schema.sql` con tipos, llaves foráneas e índices optimizados."

8. **¿Por qué automatizar tanto Excel como Power BI?**
   *Respuesta:* "Power BI es ideal para exploración interactiva y gerencial del tablero, mientras que el reporte Excel automatizado con `openpyxl` (con filtros y formato condicional) permite distribuir cortes diarios/semanales por correo a equipos operativos sin depender de licencias."

9. **¿Qué mejorarías en una siguiente iteración?**
   *Respuesta:* "Agregaría alertas automáticas por correo/Teams cuando `is_anomaly` sea verdadero, un endpoint en FastAPI para consultar KPIs en tiempo real y pruebas de integración contra PostgreSQL con Docker."
