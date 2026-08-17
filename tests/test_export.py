"""Tests de la capa de exportacion a Parquet.

Los Parquet son lo unico que se versiona del pipeline, y de ellos vive el
tablero: si un mart deja de exportarse o cambia de columnas sin aviso, el
tablero se rompe en produccion y no en desarrollo.
"""

from __future__ import annotations

import pytest

from compras_peru import export


class TestExportar:
    def test_escribe_todos_los_marts(self, warehouse, tmp_path):
        escritos = export.exportar_marts(warehouse, tmp_path)
        esperados = set(export.MARTS_COMPLETOS) | {n for n, _ in export.MARTS_FILTRADOS}
        assert set(escritos) == esperados
        for nombre in esperados:
            assert (tmp_path / f"{nombre}.parquet").exists()

    def test_los_parquet_se_vuelven_a_leer(self, warehouse, tmp_path):
        export.exportar_marts(warehouse, tmp_path)
        df = export.cargar_mart("mart_resumen_anual", tmp_path)
        assert len(df) > 0
        assert "anio" in df.columns
        assert "monto_pen" in df.columns

    def test_el_mart_de_entidades_va_completo(self, warehouse, tmp_path):
        """Los KPI salen de aqui: no puede exportarse truncado."""
        export.exportar_marts(warehouse, tmp_path)
        exportado = len(export.cargar_mart("mart_entidad_anio", tmp_path))
        en_warehouse = warehouse.execute("SELECT count(*) FROM mart_entidad_anio").fetchone()[0]
        assert exportado == en_warehouse

    def test_error_claro_si_falta_el_archivo(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="compras-peru build"):
            export.cargar_mart("mart_inexistente", tmp_path)


class TestColumnasQueUsaElTablero:
    """Contrato entre el modelo y el tablero: si cambia, hay que actualizar ambos."""

    COLUMNAS = {
        "mart_resumen_anual": [
            "anio", "contratos", "monto_pen", "pct_monto_cierre_anio",
            "contratos_con_bandera", "regimen_cobertura",
        ],
        "mart_riesgo_entidad": [
            "codigo_entidad", "nombre_entidad", "departamento", "nivel_gobierno",
            "indice_riesgo", "contratos", "monto_pen", "n_inhabilitado", "n_resuelto",
        ],
        "mart_entidad_anio": ["codigo_entidad", "anio", "contratos", "monto_pen"],
        "mart_departamento": ["departamento", "anio", "monto_pen", "pct_proveedor_local"],
    }

    @pytest.mark.parametrize("mart", list(COLUMNAS))
    def test_el_mart_expone_lo_que_el_tablero_espera(self, warehouse, tmp_path, mart):
        export.exportar_marts(warehouse, tmp_path)
        df = export.cargar_mart(mart, tmp_path)
        faltantes = set(self.COLUMNAS[mart]) - set(df.columns)
        assert not faltantes, f"{mart} no expone {sorted(faltantes)}"
