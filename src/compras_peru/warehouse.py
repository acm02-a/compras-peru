"""Construccion del warehouse DuckDB a partir de los datos limpios.

El pipeline tiene dos mitades bien separadas:

1. Python carga los DataFrames limpios como tablas `stg_*` (staging).
2. SQL versionado en `sql/` construye dimensiones, hechos y marts.

La logica analitica vive en SQL a proposito: es la capa que un analista de datos
puede leer, auditar y modificar sin tocar el codigo de ingesta.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd

from . import clean
from .config import (
    DIR_SQL,
    FUENTES_MAESTRAS,
    RUTA_WAREHOUSE,
    asegurar_directorios,
    fuentes_contratos,
    fuentes_proveedores,
)

log = logging.getLogger(__name__)


@dataclass
class ResultadoBuild:
    ruta: Path
    tablas: dict[str, int]
    scripts_ejecutados: list[str]

    def resumen(self) -> str:
        lineas = [f"warehouse: {self.ruta}"]
        for tabla, filas in sorted(self.tablas.items()):
            lineas.append(f"  {tabla:<34} {filas:>9,} filas")
        return "\n".join(lineas)


def cargar_staging(con: duckdb.DuckDBPyConnection, anios: tuple[int, ...] | None = None) -> None:
    """Lee los archivos crudos, los limpia y los registra como tablas stg_*."""
    maestras = {f.nombre: f for f in FUENTES_MAESTRAS}

    contratos = [
        clean.limpiar_contratos(fuente, anio)
        for fuente, anio in _emparejar(fuentes_contratos(anios))
    ]
    stg_contratos = pd.concat(contratos, ignore_index=True)

    padrones = [
        clean.limpiar_proveedores(fuente, anio)
        for fuente, anio in _emparejar(fuentes_proveedores(anios))
    ]
    stg_proveedores = clean.consolidar_proveedores(padrones)

    stg_entidades = clean.limpiar_entidades(maestras["entidades"])
    stg_sancionados = clean.limpiar_sancionados(maestras["sancionados"])
    stg_penalidades = clean.limpiar_penalidades(maestras["penalidades"])

    for nombre, df in (
        ("stg_contratos", stg_contratos),
        ("stg_proveedores", stg_proveedores),
        ("stg_entidades", stg_entidades),
        ("stg_sancionados", stg_sancionados),
        ("stg_penalidades", stg_penalidades),
    ):
        # `register` expone el DataFrame como vista; el CREATE TABLE lo
        # materializa para que el resto del pipeline no dependa de Python.
        con.register(f"_tmp_{nombre}", df)
        con.execute(f"CREATE OR REPLACE TABLE {nombre} AS SELECT * FROM _tmp_{nombre}")
        con.unregister(f"_tmp_{nombre}")
        log.info("%s: %d filas en staging", nombre, len(df))


def _emparejar(fuentes: list) -> list[tuple]:
    """Asocia cada fuente anual con su anio, leyendolo del nombre."""
    return [(f, int(f.nombre.rsplit("_", 1)[1])) for f in fuentes]


def scripts_sql() -> list[Path]:
    """Los scripts se ejecutan en orden lexicografico: el prefijo numerico manda."""
    return sorted(DIR_SQL.glob("*.sql"))


def ejecutar_sql(con: duckdb.DuckDBPyConnection) -> list[str]:
    ejecutados = []
    for script in scripts_sql():
        log.info("ejecutando %s", script.name)
        con.execute(script.read_text(encoding="utf-8"))
        ejecutados.append(script.name)
    return ejecutados


def construir(anios: tuple[int, ...] | None = None, ruta: Path | None = None) -> ResultadoBuild:
    """Reconstruye el warehouse completo desde los archivos crudos."""
    asegurar_directorios()
    ruta = ruta or RUTA_WAREHOUSE
    try:
        ruta.unlink(missing_ok=True)
    except PermissionError as exc:
        raise WarehouseOcupado(
            f"No se pudo reemplazar {ruta}: otro proceso lo tiene abierto. "
            "Cierra el tablero de Streamlit o cualquier sesion de DuckDB y reintenta."
        ) from exc

    # DuckDB no cierra la conexion al salir del `with`, solo la transaccion:
    # hay que cerrarla a mano o el archivo queda bloqueado en Windows.
    con = duckdb.connect(str(ruta))
    try:
        cargar_staging(con, anios)
        ejecutados = ejecutar_sql(con)
        tablas = _conteos(con)
    finally:
        con.close()

    return ResultadoBuild(ruta=ruta, tablas=tablas, scripts_ejecutados=ejecutados)


def _conteos(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    nombres = [
        fila[0]
        for fila in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
    ]
    return {
        nombre: con.execute(f"SELECT count(*) FROM {nombre}").fetchone()[0] for nombre in nombres
    }


class WarehouseOcupado(RuntimeError):
    """Otro proceso tiene el archivo abierto."""


def conectar(ruta: Path | None = None, solo_lectura: bool = True) -> duckdb.DuckDBPyConnection:
    """Abre el warehouse ya construido."""
    ruta = ruta or RUTA_WAREHOUSE
    if not ruta.exists():
        raise FileNotFoundError(
            f"No existe {ruta}. Corre `compras-peru build` para construir el warehouse."
        )
    try:
        return duckdb.connect(str(ruta), read_only=solo_lectura)
    except duckdb.IOException as exc:
        # En Windows el archivo queda bloqueado mientras otro proceso lo tenga
        # abierto: tipicamente el tablero de Streamlit corriendo en otra
        # terminal. El error crudo de DuckDB no sugiere que hacer.
        raise WarehouseOcupado(
            f"No se pudo abrir {ruta}: otro proceso lo tiene abierto. "
            "Cierra el tablero de Streamlit o cualquier sesion de DuckDB y reintenta."
        ) from exc
