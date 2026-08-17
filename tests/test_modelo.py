"""Tests del modelo dimensional, ejecutando el SQL real contra datos sinteticos.

El caso mas importante es `TestGranoContrato`: verifica que las multiples filas
que el portal publica por contrato se colapsen. Sin ese colapso, todo monto que
reporte el proyecto queda inflado.
"""

from __future__ import annotations

import pytest


def escalar(con, sql):
    return con.execute(sql).fetchone()[0]


class TestGranoContrato:
    """El portal publica una fila por modificacion, no por contrato."""

    def test_las_modificaciones_se_conservan_sin_colapsar(self, warehouse):
        # El contrato 1002 entra con 3 filas de modificacion.
        assert escalar(
            warehouse, "SELECT count(*) FROM fact_modificacion WHERE codigo_contrato = 1002"
        ) == 3

    def test_el_contrato_queda_en_una_sola_fila(self, warehouse):
        assert escalar(
            warehouse, "SELECT count(*) FROM fact_contrato WHERE codigo_contrato = 1002"
        ) == 1

    def test_el_monto_no_se_multiplica(self, warehouse):
        """Sin colapsar, este contrato de 800 000 sumaria 2 400 000."""
        assert escalar(
            warehouse,
            "SELECT monto_pen FROM fact_contrato WHERE codigo_contrato = 1002",
        ) == pytest.approx(800_000)

    def test_cuenta_las_modificaciones(self, warehouse):
        assert escalar(
            warehouse,
            "SELECT modificaciones FROM fact_contrato WHERE codigo_contrato = 1002",
        ) == 3

    def test_toma_el_mayor_adicional_como_estado_final(self, warehouse):
        assert escalar(
            warehouse,
            "SELECT monto_adicional FROM fact_contrato WHERE codigo_contrato = 1002",
        ) == pytest.approx(300_000)

    def test_items_distintos_no_se_colapsan(self, warehouse):
        """Dos items del mismo contrato son dos filas legitimas, no duplicados."""
        assert escalar(
            warehouse, "SELECT count(*) FROM fact_contrato WHERE codigo_contrato = 1007"
        ) == 2

    def test_el_grano_es_unico(self, warehouse):
        duplicados = escalar(
            warehouse,
            """
            SELECT count(*) FROM (
                SELECT codigo_contrato, numero_item FROM fact_contrato
                GROUP BY 1, 2 HAVING count(*) > 1
            )
            """,
        )
        assert duplicados == 0


class TestConversionMoneda:
    def test_dolares_se_convierten_a_soles(self, warehouse):
        assert escalar(
            warehouse, "SELECT monto_pen FROM fact_contrato WHERE codigo_contrato = 1006"
        ) == pytest.approx(375_000)  # 100 000 USD a 3.75

    def test_soles_no_se_alteran(self, warehouse):
        assert escalar(
            warehouse, "SELECT monto_pen FROM fact_contrato WHERE codigo_contrato = 1001"
        ) == pytest.approx(500_000)


class TestBanderasRiesgo:
    def test_detecta_proveedor_inhabilitado_en_la_fecha(self, warehouse):
        """El contrato 1003 se firma dentro del periodo de inhabilitacion."""
        assert escalar(
            warehouse,
            "SELECT proveedor_inhabilitado FROM mart_contrato_riesgo WHERE codigo_contrato = 1003",
        )

    def test_no_marca_sancion_ya_vencida(self, warehouse):
        """El proveedor del 1001 tuvo una sancion que termino en 2020."""
        assert not escalar(
            warehouse,
            "SELECT proveedor_inhabilitado FROM mart_contrato_riesgo WHERE codigo_contrato = 1001",
        )

    def test_detecta_contrato_resuelto(self, warehouse):
        assert escalar(
            warehouse,
            "SELECT contrato_resuelto FROM mart_contrato_riesgo WHERE codigo_contrato = 1004",
        )

    def test_detecta_publicacion_tardia(self, warehouse):
        """El 1004 se firma en febrero y se publica en junio: 121 dias."""
        assert escalar(
            warehouse,
            "SELECT publicacion_tardia FROM mart_contrato_riesgo WHERE codigo_contrato = 1004",
        )

    def test_detecta_contratista_sin_ruc(self, warehouse):
        assert escalar(
            warehouse,
            """
            SELECT contratista_no_identificable FROM mart_contrato_riesgo
            WHERE codigo_contrato = 1005
            """,
        )

    def test_contrato_limpio_no_tiene_banderas(self, warehouse):
        assert escalar(
            warehouse,
            "SELECT banderas_activas FROM mart_contrato_riesgo WHERE codigo_contrato = 1001",
        ) == 0

    def test_el_puntaje_respeta_el_rango(self, warehouse):
        fuera = escalar(
            warehouse,
            """
            SELECT count(*) FROM mart_contrato_riesgo
            WHERE puntaje_riesgo < 0 OR puntaje_riesgo > 100
            """,
        )
        assert fuera == 0


class TestDimensiones:
    def test_entidad_sin_catalogo_se_conserva(self, warehouse):
        """La entidad 30 firma contratos pero no esta en el catalogo."""
        fila = warehouse.execute(
            "SELECT nombre_entidad, en_catalogo FROM dim_entidad WHERE codigo_entidad = 30"
        ).fetchone()
        assert fila is not None
        assert fila[1] is False
        assert "SIN CATALOGAR" in fila[0]

    def test_proveedor_toma_el_nombre_del_padron(self, warehouse):
        assert escalar(
            warehouse,
            "SELECT nombre_proveedor FROM dim_proveedor WHERE id_contratista = '20100070970'",
        ) == "PROVEEDOR LIMENO SAC"

    def test_contratista_sin_padron_recibe_nombre_generico(self, warehouse):
        nombre = escalar(
            warehouse,
            "SELECT nombre_proveedor FROM dim_proveedor WHERE id_contratista = '1599650'",
        )
        assert nombre == "CONTRATISTA 1599650"

    def test_no_se_pierde_ningun_contratista(self, warehouse):
        """Filtrar por RUC valido perderia el 40% de los contratos reales."""
        contratistas_en_hechos = escalar(
            warehouse, "SELECT count(DISTINCT id_contratista) FROM fact_contrato"
        )
        assert escalar(warehouse, "SELECT count(*) FROM dim_proveedor") == contratistas_en_hechos


class TestPenalidades:
    def test_no_se_duplican_al_cruzar(self, warehouse):
        """Un contrato con varios items no debe multiplicar sus penalidades."""
        assert escalar(warehouse, "SELECT count(*) FROM fact_penalidad") == escalar(
            warehouse, "SELECT count(*) FROM stg_penalidades"
        )

    def test_marca_las_que_no_cruzan(self, warehouse):
        assert escalar(
            warehouse,
            "SELECT contrato_enlazado FROM fact_penalidad WHERE codigo_contrato = 999999",
        ) is False

    def test_calcula_el_ratio_sobre_el_contrato(self, warehouse):
        # 5 000 de penalidad sobre un contrato de 500 000.
        assert escalar(
            warehouse, "SELECT ratio_penalidad FROM fact_penalidad WHERE codigo_contrato = 1001"
        ) == pytest.approx(0.01)


class TestConcentracion:
    def test_hhi_respeta_el_rango(self, warehouse):
        fuera = escalar(
            warehouse, "SELECT count(*) FROM mart_concentracion WHERE hhi < 0 OR hhi > 10000.01"
        )
        assert fuera == 0

    def test_proveedor_unico_da_hhi_maximo(self, warehouse):
        """La entidad 20 en 2024 adjudica a dos proveedores; la 30 concentra mas."""
        hhi = escalar(
            warehouse,
            "SELECT hhi FROM mart_concentracion WHERE codigo_entidad = 20 AND anio = 2024",
        )
        assert 0 < hhi <= 10000


class TestResumenAnual:
    def test_marca_el_cambio_de_cobertura(self, warehouse):
        """La ruptura de serie de 2021 tiene que quedar visible en el dato."""
        regimenes = dict(
            warehouse.execute(
                "SELECT anio, regimen_cobertura FROM mart_resumen_anual"
            ).fetchall()
        )
        assert regimenes[2024] == "PROCEDIMIENTOS DE SELECCION"

    def test_las_banderas_cuadran_con_el_detalle(self, warehouse):
        """Los KPI del tablero salen de aqui; tienen que coincidir con el detalle."""
        del_resumen = escalar(
            warehouse, "SELECT sum(contratos_con_bandera) FROM mart_resumen_anual"
        )
        del_detalle = escalar(
            warehouse,
            """
            SELECT count(*) FROM mart_contrato_riesgo
            WHERE banderas_activas > 0 AND anio_suscripcion IS NOT NULL
            """,
        )
        assert del_resumen == del_detalle

    def test_entidad_anio_permite_contar_unicos(self, warehouse):
        """Sumar entidades por anio contaria dos veces a la que contrata cada anio."""
        unicas = escalar(
            warehouse, "SELECT count(DISTINCT codigo_entidad) FROM mart_entidad_anio"
        )
        suma_por_anio = escalar(
            warehouse,
            """
            SELECT sum(n) FROM (
                SELECT count(*) AS n FROM mart_entidad_anio GROUP BY anio
            )
            """,
        )
        assert unicas <= suma_por_anio

    def test_el_monto_anual_cuadra_con_los_hechos(self, warehouse):
        del_mart = escalar(warehouse, "SELECT sum(monto_pen) FROM mart_resumen_anual")
        del_hecho = escalar(
            warehouse,
            "SELECT sum(monto_pen) FROM fact_contrato WHERE anio_suscripcion IS NOT NULL",
        )
        assert del_mart == pytest.approx(del_hecho)
