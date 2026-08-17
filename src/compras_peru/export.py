"""Exporta los marts a Parquet para que el tablero no dependa del warehouse.

El archivo DuckDB completo pesa demasiado para versionarlo. Los marts, en
cambio, son agregados chicos: se commitean y con eso el tablero y el reporte
funcionan recien clonado el repo, sin descargar 90 MB del portal ni esperar el
build. Es la misma idea de separar la capa de servicio de la de procesamiento.
"""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from .config import DIR_EXPORTS

log = logging.getLogger(__name__)

#: Marts que se publican completos. Son agregados chicos, y de ellos salen los
#: KPI del tablero: un numero global nunca puede calcularse sobre un mart
#: truncado, porque terminaria reportando el limite del export.
#:
#: `mart_contrato_riesgo` y `mart_proveedor`, en cambio, se exportan filtrados:
#: a nivel de contrato son cientos de miles de filas y solo se usan para el
#: detalle navegable, no para totales.
MARTS_COMPLETOS = (
    "mart_resumen_anual",
    "mart_riesgo_entidad",
    "mart_concentracion",
    "mart_departamento",
    "mart_entidad_anio",
)

#: (nombre exportado, consulta)
MARTS_FILTRADOS: tuple[tuple[str, str], ...] = (
    (
        "mart_contrato_riesgo",
        """
        SELECT * FROM mart_contrato_riesgo
        WHERE banderas_activas > 0
        ORDER BY puntaje_riesgo DESC, monto_pen DESC
        LIMIT 20000
        """,
    ),
    (
        "mart_proveedor",
        """
        SELECT * FROM mart_proveedor
        WHERE contratos >= 2 OR con_antecedentes
        ORDER BY monto_pen DESC
        LIMIT 20000
        """,
    ),
)


def exportar_marts(con: duckdb.DuckDBPyConnection, destino: Path | None = None) -> dict[str, int]:
    destino = destino or DIR_EXPORTS
    destino.mkdir(parents=True, exist_ok=True)
    escritos: dict[str, int] = {}

    for tabla in MARTS_COMPLETOS:
        escritos[tabla] = _escribir(con, f"SELECT * FROM {tabla}", destino / f"{tabla}.parquet")
    for nombre, consulta in MARTS_FILTRADOS:
        escritos[nombre] = _escribir(con, consulta, destino / f"{nombre}.parquet")

    return escritos


def _escribir(con: duckdb.DuckDBPyConnection, consulta: str, ruta: Path) -> int:
    ruta_sql = str(ruta).replace("\\", "/")
    con.execute(f"COPY ({consulta}) TO '{ruta_sql}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    filas = con.execute(f"SELECT count(*) FROM ({consulta})").fetchone()[0]
    log.info("%s: %d filas (%.0f KB)", ruta.name, filas, ruta.stat().st_size / 1024)
    return filas


def cargar_mart(nombre: str, destino: Path | None = None):
    """Lee un mart exportado. Es la puerta de entrada del tablero."""
    import pandas as pd

    destino = destino or DIR_EXPORTS
    ruta = destino / f"{nombre}.parquet"
    if not ruta.exists():
        raise FileNotFoundError(
            f"Falta {ruta}. Corre `compras-peru build` y luego `compras-peru export`."
        )
    return pd.read_parquet(ruta)
