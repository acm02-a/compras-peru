"""Interfaz de linea de comandos del pipeline.

    compras-peru fetch     descarga los datos del portal
    compras-peru build     reconstruye el warehouse
    compras-peru check     corre los tests de calidad
    compras-peru export    escribe los marts a Parquet
    compras-peru report    genera el reporte HTML
    compras-peru all       todo lo anterior, en orden
"""

from __future__ import annotations

import argparse
import logging
import sys

from . import export as export_mod
from . import quality, warehouse
from .config import DIR_DOCS, RUTA_WAREHOUSE, asegurar_directorios
from .extract import ErrorDescarga, descargar_todo
from .warehouse import WarehouseOcupado

log = logging.getLogger("compras_peru")


def _anios(valor: str | None) -> tuple[int, ...] | None:
    if not valor:
        return None
    return tuple(int(a) for a in valor.replace(" ", "").split(",") if a)


def cmd_fetch(args) -> int:
    resultados = descargar_todo(anios=_anios(args.anios), forzar=args.forzar)
    nuevos = sum(not r.desde_cache for r in resultados)
    print(f"{len(resultados)} fuentes disponibles ({nuevos} descargadas, "
          f"{len(resultados) - nuevos} desde cache)")
    return 0


def cmd_build(args) -> int:
    resultado = warehouse.construir(anios=_anios(args.anios))
    print(resultado.resumen())
    return 0


def cmd_check(args) -> int:
    con = warehouse.conectar()
    try:
        resultados = quality.ejecutar(con)
    finally:
        con.close()

    print(quality.resumen(resultados))
    destino = quality.exportar(resultados, DIR_DOCS / "calidad.json")
    print(f"reporte: {destino}")

    # Solo los ERROR tumban el pipeline: los AVISO describen el dato de origen.
    if quality.hay_errores(resultados):
        print("\nFallo: hay reglas del modelo incumplidas.", file=sys.stderr)
        return 1
    return 0


def cmd_export(args) -> int:
    con = warehouse.conectar()
    try:
        escritos = export_mod.exportar_marts(con)
    finally:
        con.close()
    for nombre, filas in escritos.items():
        print(f"  {nombre:<26} {filas:>7,} filas")
    return 0


def cmd_report(args) -> int:
    from .report import generar_reporte

    con = warehouse.conectar()
    try:
        ruta = generar_reporte(con)
    finally:
        con.close()
    print(f"reporte: {ruta}")
    return 0


def cmd_all(args) -> int:
    for etapa in (cmd_fetch, cmd_build, cmd_export, cmd_report):
        codigo = etapa(args)
        if codigo:
            return codigo
    return cmd_check(args)


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compras-peru",
        description="Pipeline analitico de las compras publicas del Peru",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="log detallado")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_fetch = sub.add_parser("fetch", help="descarga los datos del portal CONOSCE")
    p_fetch.add_argument("--anios", help="lista separada por comas, ej. 2023,2024,2025")
    p_fetch.add_argument("--forzar", action="store_true", help="ignora la cache local")
    p_fetch.set_defaults(func=cmd_fetch)

    p_build = sub.add_parser("build", help="reconstruye el warehouse DuckDB")
    p_build.add_argument("--anios", help="lista separada por comas")
    p_build.set_defaults(func=cmd_build)

    p_check = sub.add_parser("check", help="corre los tests de calidad de datos")
    p_check.set_defaults(func=cmd_check)

    p_export = sub.add_parser("export", help="escribe los marts a Parquet")
    p_export.set_defaults(func=cmd_export)

    p_report = sub.add_parser("report", help="genera el reporte HTML")
    p_report.set_defaults(func=cmd_report)

    p_all = sub.add_parser("all", help="fetch + build + export + report + check")
    p_all.add_argument("--anios", help="lista separada por comas")
    p_all.add_argument("--forzar", action="store_true")
    p_all.set_defaults(func=cmd_all)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(message)s",
    )
    asegurar_directorios()

    # `fetch`, `build` y `all` son justamente los que crean el warehouse; el
    # resto no tiene nada que leer si todavia no existe.
    necesita_warehouse = args.comando not in {"fetch", "build", "all"}
    if necesita_warehouse and not RUTA_WAREHOUSE.exists():
        print(
            f"No existe {RUTA_WAREHOUSE}. Corre `compras-peru build` primero.",
            file=sys.stderr,
        )
        return 1

    # Los dos fallos previsibles del pipeline son que el portal no responda y
    # que el archivo este bloqueado por otro proceso. Ninguno merece un stack
    # trace: son situaciones normales con una accion clara para el usuario.
    try:
        return args.func(args)
    except (WarehouseOcupado, ErrorDescarga) as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
