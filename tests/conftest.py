"""Fixtures compartidos: un warehouse sintetico completo, en memoria.

Construir el warehouse contra datos inventados (y no contra los 90 MB del
portal) permite que los tests corran en segundos en CI y, sobre todo, que cada
caso limite este puesto a proposito: el contrato con tres modificaciones, el
proveedor inhabilitado, el contratista sin RUC.
"""

from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from compras_peru.warehouse import ejecutar_sql

HOY = pd.Timestamp("2025-06-30")


def _contrato(
    codigo: int,
    entidad: int,
    contratista: str,
    monto: float,
    suscripcion: str,
    *,
    item: int = 1,
    adicional: float = 0.0,
    reduccion: float = 0.0,
    prorroga: float = 0.0,
    resolucion: bool = False,
    publicacion: str | None = None,
    objeto: str = "SERVICIO",
    moneda: str = "PEN",
) -> dict:
    fecha_sus = pd.Timestamp(suscripcion)
    fecha_pub = pd.Timestamp(publicacion) if publicacion else fecha_sus + pd.Timedelta(days=3)
    ruc = contratista if len(contratista) == 11 else None
    return {
        "codigo_entidad": entidad,
        "codigo_convocatoria": 900000 + codigo,
        "descripcion": f"{objeto} DE PRUEBA {codigo}",
        "codigo_contrato": codigo,
        "numero_contrato": f"CONTRATO {codigo}",
        "numero_item": item,
        "monto_total": monto,
        "monto_item": monto,
        "monto_adicional": adicional,
        "monto_reduccion": reduccion,
        "monto_prorroga": prorroga,
        "monto_complementario": 0.0,
        "ruc_contratista": ruc,
        "id_contratista": contratista,
        "tiene_ruc": ruc is not None,
        "ruc_valido": ruc is not None,
        "contratista_extranjero": False,
        "tiene_resolucion": resolucion,
        "fecha_publicacion": fecha_pub,
        "fecha_suscripcion": fecha_sus,
        "fecha_inicio": fecha_sus,
        "fecha_fin": fecha_sus + pd.Timedelta(days=180),
        "fecha_fin_actualizada": fecha_sus + pd.Timedelta(days=180),
        "anio_archivo": fecha_sus.year,
        "moneda": moneda,
        "tipo_cambio": 3.75 if moneda == "USD" else 1.0,
        "objeto": objeto,
        "duracion_dias": 180,
        "dias_para_publicar": (fecha_pub - fecha_sus).days,
    }


@pytest.fixture
def contratos_sinteticos() -> pd.DataFrame:
    filas = [
        # Contrato 1001: UNA fila, sin modificaciones.
        _contrato(1001, 10, "20100070970", 500_000, "2024-03-15", objeto="BIEN"),
        # Contrato 1002: TRES filas = tres modificaciones del mismo contrato.
        # Es el caso que el portal publica sin avisar. El monto real es 800 000,
        # no 2 400 000.
        _contrato(1002, 10, "20131312955", 800_000, "2024-05-20", adicional=0),
        _contrato(1002, 10, "20131312955", 800_000, "2024-05-20", adicional=120_000),
        _contrato(1002, 10, "20131312955", 800_000, "2024-05-20", adicional=300_000,
                  reduccion=50_000),
        # Contrato 1003: adjudicado a un proveedor INHABILITADO ese dia.
        _contrato(1003, 20, "20492093042", 1_200_000, "2024-08-10", objeto="OBRA"),
        # Contrato 1004: resuelto, y publicado 120 dias tarde.
        _contrato(1004, 20, "20100070970", 300_000, "2024-02-01",
                  resolucion=True, publicacion="2024-06-01"),
        # Contrato 1005: contratista sin RUC (identificador de 7 digitos).
        _contrato(1005, 30, "1599650", 250_000, "2024-09-05"),
        # Contrato 1006: en dolares, para probar la conversion.
        _contrato(1006, 30, "20100070970", 100_000, "2024-10-01", moneda="USD"),
        # Contrato 1007: dos items del mismo contrato: dos filas legitimas.
        _contrato(1007, 10, "20131312955", 400_000, "2025-01-15", item=1),
        _contrato(1007, 10, "20492093042", 600_000, "2025-01-15", item=2),
    ]
    return pd.DataFrame(filas)


@pytest.fixture
def entidades_sinteticas() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"codigo_entidad": 10, "ruc_entidad": "20131312955",
             "nombre_entidad": "MUNICIPALIDAD DISTRITAL DE PRUEBA", "departamento": "LIMA",
             "provincia": "LIMA", "distrito": "MIRAFLORES", "estado": "ACTIVO",
             "nivel_gobierno": "LOCAL"},
            {"codigo_entidad": 20, "ruc_entidad": "20100070970",
             "nombre_entidad": "GOBIERNO REGIONAL DE PRUEBA", "departamento": "CUSCO",
             "provincia": "CUSCO", "distrito": "CUSCO", "estado": "ACTIVO",
             "nivel_gobierno": "REGIONAL"},
            # La entidad 30 NO esta en el catalogo: prueba el LEFT JOIN.
        ]
    )


@pytest.fixture
def proveedores_sinteticos() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"ruc_proveedor": "20100070970", "nombre_proveedor": "PROVEEDOR LIMENO SAC",
             "pais_origen": "PERU", "departamento_proveedor": "LIMA",
             "provincia_proveedor": "LIMA", "distrito_proveedor": "SURCO",
             "tipo_registro": "PROVEEDOR DE BIENES", "anio_padron": 2024},
            {"ruc_proveedor": "20131312955", "nombre_proveedor": "CONSTRUCTORA CUSQUENA SA",
             "pais_origen": "PERU", "departamento_proveedor": "CUSCO",
             "provincia_proveedor": "CUSCO", "distrito_proveedor": "CUSCO",
             "tipo_registro": "EJECUTOR DE OBRAS", "anio_padron": 2024},
            {"ruc_proveedor": "20492093042", "nombre_proveedor": "SERVICIOS SANCIONADOS EIRL",
             "pais_origen": "PERU", "departamento_proveedor": "LIMA",
             "provincia_proveedor": "LIMA", "distrito_proveedor": "ATE",
             "tipo_registro": "PROVEEDOR DE SERVICIOS", "anio_padron": 2024},
        ]
    )


@pytest.fixture
def sancionados_sinteticos() -> pd.DataFrame:
    return pd.DataFrame(
        [
            # Inhabilitacion que cubre la fecha del contrato 1003 (2024-08-10).
            {"ruc_proveedor": "20492093042", "nombre_proveedor": "SERVICIOS SANCIONADOS EIRL",
             "fecha_inicio_sancion": pd.Timestamp("2024-01-01"),
             "fecha_fin_sancion": pd.Timestamp("2025-12-31"),
             "numero_resolucion": "123-2024-TCE", "motivo_sancion": "RESOLUCION DE CONTRATO",
             "sancion_abierta": False},
            # Sancion ya vencida: NO debe marcar nada.
            {"ruc_proveedor": "20100070970", "nombre_proveedor": "PROVEEDOR LIMENO SAC",
             "fecha_inicio_sancion": pd.Timestamp("2019-01-01"),
             "fecha_fin_sancion": pd.Timestamp("2020-01-01"),
             "numero_resolucion": "007-2019-TCE", "motivo_sancion": "INFORMACION INEXACTA",
             "sancion_abierta": False},
        ]
    )


@pytest.fixture
def penalidades_sinteticas() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"codigo_contrato": 1001, "ruc_proveedor": "20100070970",
             "tipo_penalidad": "POR MORA", "objeto_contrato": "BIEN",
             "nombre_entidad": "MUNICIPALIDAD DISTRITAL DE PRUEBA",
             "fecha_penalidad": pd.Timestamp("2024-06-01"),
             "motivo_penalidad": "ENTREGA TARDIA", "monto_penalidad": 5_000.0},
            # Penalidad de un contrato que no existe en el periodo cargado.
            {"codigo_contrato": 999999, "ruc_proveedor": "20131312955",
             "tipo_penalidad": "OTRA PENALIDAD", "objeto_contrato": "OBRA",
             "nombre_entidad": "ENTIDAD ANTIGUA",
             "fecha_penalidad": pd.Timestamp("2019-03-01"),
             "motivo_penalidad": "INCUMPLIMIENTO", "monto_penalidad": 12_000.0},
        ]
    )


@pytest.fixture
def warehouse(
    contratos_sinteticos,
    entidades_sinteticas,
    proveedores_sinteticos,
    sancionados_sinteticos,
    penalidades_sinteticas,
):
    """Warehouse completo en memoria, construido con el SQL real del proyecto."""
    con = duckdb.connect(":memory:")
    tablas = {
        "stg_contratos": contratos_sinteticos,
        "stg_entidades": entidades_sinteticas,
        "stg_proveedores": proveedores_sinteticos,
        "stg_sancionados": sancionados_sinteticos,
        "stg_penalidades": penalidades_sinteticas,
    }
    for nombre, df in tablas.items():
        con.register(f"_tmp_{nombre}", df)
        con.execute(f"CREATE TABLE {nombre} AS SELECT * FROM _tmp_{nombre}")
        con.unregister(f"_tmp_{nombre}")

    ejecutar_sql(con)
    yield con
    con.close()
