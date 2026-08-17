# compras-peru

[![tests](https://github.com/acm02-a/compras-peru/actions/workflows/tests.yml/badge.svg)](https://github.com/acm02-a/compras-peru/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![duckdb](https://img.shields.io/badge/duckdb-1.x-yellow)](https://duckdb.org/)
[![licencia](https://img.shields.io/badge/licencia-MIT-green)](LICENSE)

Pipeline analítico de extremo a extremo sobre las **compras públicas del Perú**:
descarga los datos abiertos del portal CONOSCE, los modela en un star schema
sobre DuckDB, los somete a 35 reglas de calidad y produce un tablero de riesgo
que prioriza qué contratos vale la pena auditar.

**[Ver el reporte publicado →](https://acm02-a.github.io/compras-peru/)**
(no requiere instalar nada)

303 465 contratos · 2 787 entidades · 37 341 proveedores · 2018-2026

---

## El hallazgo que define el proyecto

El archivo oficial de contratos **no trae una fila por contrato**. Trae una fila
por cada modificación registrada sobre el contrato — un adicional, una
reducción, una prórroga — y no hay ninguna columna que lo indique: ni un número
de modificación, ni una fecha, ni un tipo. El contrato `2293071` de 2024 aparece
seis veces, con el mismo monto y seis combinaciones distintas de adicional y
reducción.

Quien sume los montos directamente reporta **S/ 404 mil millones** cuando la
cifra real es **S/ 150 mil millones**: un factor de 2,7x.

No lo encontré leyendo el diccionario de datos — que tampoco lo menciona — sino
porque el pipeline tiene un test que verifica el grano de cada tabla:

```python
unico("fact_contrato", ["codigo_contrato", "numero_item"])
```

Ese test falló y obligó a rediseñar el modelo en dos tablas:
`fact_modificacion` conserva cada fila publicada, y `fact_contrato` colapsa el
grupo a un contrato real. Son 128 421 los contratos que traen más de una fila.
Es el motivo por el que los tests de calidad son parte del pipeline y no un
extra.

---

## Qué responde

| Pregunta | Dónde |
|---|---|
| ¿A qué proveedores se les adjudicó estando inhabilitados? | `mart_contrato_riesgo` |
| ¿Qué entidades concentran sus compras en un solo proveedor? | `mart_concentracion` (HHI) |
| ¿Qué entidades acumulan más señales de riesgo? | `mart_riesgo_entidad` |
| ¿Cuánto del gasto de cada región se queda en proveedores locales? | `mart_departamento` |
| ¿Qué proveedores dependen de un solo cliente público? | `mart_proveedor` |

### Hallazgos concretos

**Seis contratos firmados con un proveedor inhabilitado.** Cinco son del Banco de
la Nación con la misma empresa de seguridad, entre octubre y noviembre de 2022,
por S/ 22,9 millones en total. El portal publica el registro de contratos y el de
inhabilitaciones, pero nunca juntos; el cruce compara la fecha de suscripción
contra el periodo de la sanción.

**La transparencia mejoró de forma medible.** La mediana de días entre firmar un
contrato y publicarlo en SEACE cayó de 68 días en 2019 a 8 días en 2024-2025. Aun
así, 49 252 contratos se publicaron más de 90 días después de firmarse.

**La serie se rompe en 2021.** El número de contratos cae de 150 072 en 2019 a
5 948 en 2021, pero la contratación pública no se desplomó: cambió qué se
publica. Hasta 2020 el portal incluía compras menores (mediana de S/ 7 547, con
121 459 contratos bajo 8 UIT); desde 2021 solo publica contratos derivados de
procedimientos de selección (mediana de S/ 338 507, 248 contratos bajo 8 UIT).
Los montos son comparables entre años; los conteos de contratos no.

**Concentración extrema en entidades pequeñas.** Varias entidades con 15 o más
contratos en un año registran un HHI de 10 000: un único proveedor se lleva el
100% de lo adjudicado.

---

## Arquitectura

```
portal CONOSCE  ──fetch──▶  data/raw/        (xlsx + csv, ~90 MB, no versionado)
                                │
                              clean          normalización, RUC módulo 11, monedas
                                │
                            staging          stg_* en DuckDB
                                │
                              SQL            sql/*.sql — el modelo vive aquí
                                │
        ┌───────────────────────┼───────────────────────┐
   dimensiones               hechos                   marts
   dim_tiempo            fact_modificacion      mart_resumen_anual
   dim_entidad           fact_contrato          mart_concentracion
   dim_proveedor         fact_penalidad         mart_contrato_riesgo
                         fact_sancion           mart_riesgo_entidad
                                │               mart_proveedor
                                │               mart_departamento
                             check              33 reglas de calidad
                                │
                    ┌───────────┴───────────┐
              export (parquet)         report (html)
                    │                       │
              tablero Streamlit        GitHub Pages
```

La lógica analítica está en **SQL versionado**, no en Python. Python descarga,
normaliza y orquesta; el modelo dimensional y los marts son archivos `.sql` que
un analista puede leer y modificar sin tocar el código de ingesta.

Los marts se exportan a Parquet (**2 MB en total**) y sí se versionan: el tablero
y el reporte funcionan recién clonado el repositorio, sin descargar nada.

---

## Cómo correrlo

```bash
pip install -e ".[dashboard,dev]"
```

```bash
compras-peru all
```

`all` encadena las cinco etapas. También se pueden correr sueltas:

```bash
compras-peru fetch --anios 2023,2024,2025
```

```bash
compras-peru build && compras-peru check
```

```bash
streamlit run app/dashboard.py
```

`fetch` cachea cada archivo en `data/raw/`, así que repetir el comando no vuelve
a descargar. Las fuentes apuntan a los acortadores oficiales del portal en vez de
a las URLs finales: el Estado versiona los archivos y las URLs directas se rompen
en cada publicación.

---

## Tests de calidad de datos

35 reglas declarativas (27 de tipo error, 8 de aviso), en la línea de dbt: cada
una es una consulta que devuelve las filas que **incumplen** la regla, y cero
filas es aprobar.

```python
unico("fact_contrato", ["codigo_contrato", "numero_item"])
relacion("fact_contrato", "codigo_entidad", "dim_entidad", "codigo_entidad")
valores_aceptados("fact_contrato", "moneda", ["PEN", "USD", "EUR", "OTRA"])
expresion("hhi_en_rango", "mart_concentracion", "hhi < 0 OR hhi > 10000.01")
```

La distinción entre **ERROR** y **AVISO** es deliberada:

- **ERROR** — el modelo está mal construido y los números no se pueden publicar.
  Tumba el pipeline.
- **AVISO** — el dato de origen viene sucio. Eso es información sobre el Estado
  peruano, no un fallo del pipeline, y queda registrado en `docs/calidad.json`.

Los avisos que devuelve el dataset completo:

| Aviso | Filas | Qué significa |
|---|---|---|
| `contratista_sin_ruc` | 29 832 | El diccionario oficial define 11 dígitos; el portal publica identificadores de 5 a 10 |
| `penalidad_sin_contrato` | 5 808 | El código de contrato cambió de formato hasta 2020 y no cruza |
| `publicacion_muy_tardia` | 689 | Contratos publicados más de un año después de firmarse |
| `vigencia_invertida` | 409 | La vigencia termina antes de empezar |
| `monto_no_positivo` | 44 | Contratos registrados en cero o negativo |
| `entidad_sin_catalogar` | 1 | Firma contratos pero no figura en el catálogo oficial |

Descartar los 29 832 contratistas sin RUC habría borrado el 40% de los contratos.
El modelo los conserva con su identificador original y usa el RUC solo cuando
existe de verdad.

---

## Supuestos y límites

Todo proyecto de datos toma decisiones que el dato no resuelve solo. Estas son
las de este, declaradas para que se puedan discutir:

- **Tipo de cambio fijo.** El portal publica la moneda del contrato pero no el
  tipo de cambio de la fecha de suscripción. Se usa una referencia constante
  (USD 3,75 / EUR 4,05). Afecta al 0,9% de los contratos.
- **Las modificaciones se colapsan con `max()`.** Se interpreta el mayor valor
  observado como estado acumulado final. El archivo no publica ni el orden ni la
  fecha de cada modificación, así que sumarlas asumiría que son incrementales,
  cosa que el dato no respalda.
- **El objeto contractual se infiere del texto libre.** El archivo de contratos
  no lo publica. Se clasifica por palabras clave, y el orden importa: una
  supervisión de obra es una consultoría, no una obra.
- **Cobertura.** Solo contratos derivados de procedimientos de selección
  publicados en SEACE. No incluye órdenes de compra directas bajo 8 UIT, que son
  la mayoría de operaciones del Estado aunque una fracción menor del monto.

**Lo que este proyecto no afirma.** Ninguna bandera prueba una irregularidad. Un
contrato firmado con un proveedor inhabilitado puede responder a una sanción
posterior aplicada con efecto retroactivo, o a un error de registro en cualquiera
de los dos padrones. El objetivo es priorizar qué revisar, no concluir.

---

## Índice de riesgo

El puntaje por contrato pondera siete señales; el índice por entidad combina
cinco y está acotado a 0-100. Las ponderaciones son una decisión de diseño, no un
resultado estadístico, y están a la vista en
[`sql/12_mart_contrato_riesgo.sql`](sql/12_mart_contrato_riesgo.sql) y
[`sql/14_mart_riesgo_entidad.sql`](sql/14_mart_riesgo_entidad.sql) para que se
puedan discutir en vez de tener que confiar en ellas.

| Señal | Peso | Criterio |
|---|---|---|
| Proveedor inhabilitado ese día | 35 | Cruce temporal contra el registro de sanciones |
| Contrato resuelto o anulado | 25 | Campo `tieneresolucion` del portal |
| Adicionales sobre 30% | 15 | La norma permite hasta 25% (15% en obras) |
| Proveedor con penalidades previas | 10 | Penalidad anterior a la fecha del contrato |
| Cuatro o más modificaciones | 5 | Conteo de filas del archivo original |
| Publicado 90+ días después de firmar | 5 | Brecha entre suscripción y publicación |
| Contratista sin RUC identificable | 5 | Identificador que no es un RUC de 11 dígitos |

Las entidades con menos de 10 contratos quedan fuera del ranking: con pocos casos
cualquier porcentaje salta al extremo y el ranking se llena de entidades que
hicieron dos compras.

---

## Stack

**Python 3.11+** · **DuckDB** (motor analítico embebido, sin servidor) ·
**pandas** · **Streamlit** + **Altair** (tablero) · **pytest** (96 tests) ·
**ruff** (lint) · **GitHub Actions** (CI + Pages)

El reporte HTML no usa librerías de ploteo: los gráficos son SVG generados a
mano, así el archivo es autocontenido y no arrastra dependencias solo para
dibujar barras.

---

## Fuente de los datos

Portal [CONOSCE](https://bi.seace.gob.pe/) del **OECE** (Organismo Especializado
para las Contrataciones Públicas Eficientes, ex-OSCE), vía
[datosabiertos.gob.pe](https://www.datosabiertos.gob.pe/). Datos abiertos del
Estado peruano.

## Licencia

MIT — ver [LICENSE](LICENSE).
