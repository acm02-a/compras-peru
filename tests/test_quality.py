"""Tests del framework de calidad de datos.

Se prueba tanto que las reglas pasen sobre un modelo sano como que detecten el
problema cuando se introduce a proposito: un test de calidad que nunca falla no
esta probando nada.
"""

from __future__ import annotations

import json

from compras_peru import quality


class TestConstructoresDeReglas:
    def test_no_nulo_detecta_nulos(self, warehouse):
        warehouse.execute("CREATE TABLE t AS SELECT * FROM (VALUES (1), (NULL)) AS v(x)")
        resultado = quality.ejecutar(warehouse, (quality.no_nulo("t", "x"),))[0]
        assert resultado.filas_fallidas == 1
        assert not resultado.aprobado

    def test_unico_detecta_duplicados(self, warehouse):
        warehouse.execute("CREATE TABLE d AS SELECT * FROM (VALUES (1), (1), (2)) AS v(x)")
        resultado = quality.ejecutar(warehouse, (quality.unico("d", "x"),))[0]
        assert resultado.filas_fallidas == 1  # un grupo duplicado

    def test_unico_aprueba_cuando_no_hay_duplicados(self, warehouse):
        resultado = quality.ejecutar(
            warehouse, (quality.unico("dim_entidad", "codigo_entidad"),)
        )[0]
        assert resultado.aprobado

    def test_relacion_detecta_huerfanos(self, warehouse):
        warehouse.execute(
            "CREATE TABLE hijos AS SELECT * FROM (VALUES (99999)) AS v(codigo_entidad)"
        )
        resultado = quality.ejecutar(
            warehouse,
            (quality.relacion("hijos", "codigo_entidad", "dim_entidad", "codigo_entidad"),),
        )[0]
        assert resultado.filas_fallidas == 1

    def test_valores_aceptados_detecta_intrusos(self, warehouse):
        resultado = quality.ejecutar(
            warehouse, (quality.valores_aceptados("fact_contrato", "moneda", ["PEN"]),)
        )[0]
        # Los datos sinteticos incluyen un contrato en dolares.
        assert resultado.filas_fallidas == 1

    def test_expresion_libre(self, warehouse):
        resultado = quality.ejecutar(
            warehouse,
            (quality.expresion("negativos", "fact_contrato", "monto_pen < 0"),),
        )[0]
        assert resultado.aprobado


class TestSeveridad:
    def test_error_es_bloqueante(self, warehouse):
        warehouse.execute("CREATE TABLE b AS SELECT * FROM (VALUES (NULL)) AS v(x)")
        resultado = quality.ejecutar(
            warehouse, (quality.no_nulo("b", "x", severidad=quality.ERROR),)
        )[0]
        assert resultado.bloqueante

    def test_aviso_no_es_bloqueante(self, warehouse):
        warehouse.execute("CREATE TABLE a AS SELECT * FROM (VALUES (NULL)) AS v(x)")
        resultado = quality.ejecutar(
            warehouse, (quality.no_nulo("a", "x", severidad=quality.AVISO),)
        )[0]
        assert not resultado.aprobado
        assert not resultado.bloqueante

    def test_hay_errores_ignora_los_avisos(self, warehouse):
        warehouse.execute("CREATE TABLE c AS SELECT * FROM (VALUES (NULL)) AS v(x)")
        resultados = quality.ejecutar(
            warehouse, (quality.no_nulo("c", "x", severidad=quality.AVISO),)
        )
        assert not quality.hay_errores(resultados)


class TestSuiteCompleta:
    def test_el_modelo_sintetico_no_tiene_errores(self, warehouse):
        """Todas las reglas de severidad ERROR deben pasar sobre un modelo sano."""
        resultados = quality.ejecutar(warehouse)
        fallidos = [r.check.nombre for r in resultados if r.bloqueante]
        assert fallidos == [], f"reglas incumplidas: {fallidos}"

    def test_los_avisos_capturan_el_dato_sucio(self, warehouse):
        """El contratista sin RUC de los datos sinteticos debe salir como aviso."""
        resultados = quality.ejecutar(warehouse)
        avisos = {r.check.nombre: r.filas_fallidas for r in resultados if not r.aprobado}
        assert avisos.get("origen::contratista_sin_ruc", 0) >= 1

    def test_toda_regla_tiene_descripcion(self):
        sin_descripcion = [c.nombre for c in quality.CHECKS if not c.descripcion]
        assert sin_descripcion == []


class TestExportacion:
    def test_escribe_json_valido(self, warehouse, tmp_path):
        resultados = quality.ejecutar(warehouse, quality.CHECKS[:5])
        destino = quality.exportar(resultados, tmp_path / "calidad.json")
        datos = json.loads(destino.read_text(encoding="utf-8"))
        assert datos["total"] == 5
        assert len(datos["resultados"]) == 5
        assert "nombre" in datos["resultados"][0]

    def test_el_resumen_cuenta_bien(self, warehouse):
        resultados = quality.ejecutar(warehouse)
        texto = quality.resumen(resultados)
        assert "aprobados" in texto
        assert str(len(resultados)) in texto
