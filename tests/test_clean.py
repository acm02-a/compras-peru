"""Tests de las funciones de normalizacion."""

from __future__ import annotations

import pandas as pd
import pytest

from compras_peru.clean import (
    _clasificar_nivel_gobierno,
    _clasificar_objeto,
    consolidar_proveedores,
    normalizar_departamento,
    normalizar_ruc,
    normalizar_texto,
    ruc_valido,
)


class TestNormalizarTexto:
    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("  Municipalidad  de   San Isidro ", "MUNICIPALIDAD DE SAN ISIDRO"),
            ("Consultoría de Obra", "CONSULTORIA DE OBRA"),
            ("AÑO DEL BICENTENARIO", "ANO DEL BICENTENARIO"),
            ("", None),
            ("   ", None),
            (None, None),
        ],
    )
    def test_normaliza(self, entrada, esperado):
        assert normalizar_texto(entrada) == esperado

    def test_nan_es_nulo(self):
        assert normalizar_texto(float("nan")) is None

    def test_variantes_colapsan_al_mismo_valor(self):
        """El motivo de existir de la funcion: agrupar sin duplicar entidades."""
        variantes = [
            "Municipalidad Distrital de San Isidro",
            "MUNICIPALIDAD  DISTRITAL DE SAN ISIDRO",
            " municipalidad distrital de san isidro ",
        ]
        assert len({normalizar_texto(v) for v in variantes}) == 1


class TestRuc:
    @pytest.mark.parametrize("valor", ["20131312955", "20100070970", "10026167553"])
    def test_rucs_reales_son_validos(self, valor):
        """RUCs verificables: SUNAT, Telefonica y una persona natural del dataset."""
        assert ruc_valido(valor)

    @pytest.mark.parametrize(
        "valor",
        [
            "20131312954",  # digito verificador cambiado
            "2013131295",  # 10 digitos
            "201313129550",  # 12 digitos
            "2013131295A",
            "",
            None,
            float("nan"),  # pandas entrega los nulos asi al mapear
        ],
    )
    def test_rechaza_invalidos(self, valor):
        assert not ruc_valido(valor)

    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("20131312955", "20131312955"),
            (" 20131312955 ", "20131312955"),
            ("20-131312955", "20131312955"),  # los separadores se descartan
            ("201313129551", None),  # 12 digitos
            ("1599650", None),  # identificador de 7 digitos del portal
            (20131312955, "20131312955"),
            (None, None),
        ],
    )
    def test_normalizar(self, entrada, esperado):
        assert normalizar_ruc(entrada) == esperado


class TestDepartamento:
    def test_callao_se_unifica(self):
        """Sin esto, Callao aparece con 0% de proveedores locales."""
        assert normalizar_departamento("PROVINCIA CONSTITUCIONAL DEL CALLAO") == "CALLAO"
        assert normalizar_departamento("Callao") == "CALLAO"

    @pytest.mark.parametrize("valor", ["NO DEFINIDO", "NO DOMICILIADO"])
    def test_desconocidos_se_unifican(self, valor):
        assert normalizar_departamento(valor) == "NO DETERMINADO"

    def test_departamento_normal_pasa(self):
        assert normalizar_departamento("la libertad") == "LA LIBERTAD"


class TestClasificarObjeto:
    @pytest.mark.parametrize(
        ("descripcion", "esperado"),
        [
            ("CONSTRUCCION DE PUENTE VEHICULAR", "OBRA"),
            ("SUPERVISION DE LA OBRA DE SANEAMIENTO", "CONSULTORIA"),
            ("SERVICIO DE VIGILANCIA", "SERVICIO"),
            ("ADQUISICION DE COMPUTADORAS", "BIEN"),
            ("XYZ SIN PALABRAS CLAVE", "NO DETERMINADO"),
            (None, "NO DETERMINADO"),
        ],
    )
    def test_clasifica(self, descripcion, esperado):
        assert _clasificar_objeto(descripcion) == esperado

    def test_el_orden_de_patrones_importa(self):
        """'MEJORAMIENTO DEL SERVICIO DE AGUA' es una obra, no un servicio."""
        assert _clasificar_objeto("MEJORAMIENTO DEL SERVICIO DE AGUA POTABLE") == "OBRA"


class TestNivelGobierno:
    @pytest.mark.parametrize(
        ("nombre", "esperado"),
        [
            ("MUNICIPALIDAD DISTRITAL DE ATE", "LOCAL"),
            ("GOBIERNO REGIONAL DE CUSCO", "REGIONAL"),
            ("MINISTERIO DE SALUD", "NACIONAL"),
            ("HOSPITAL NACIONAL DOS DE MAYO", "SALUD"),
            ("UNIVERSIDAD NACIONAL DE INGENIERIA", "UNIVERSIDAD"),
            ("EMPRESA CUALQUIERA SA", "OTRO"),
            (None, "NO DETERMINADO"),
        ],
    )
    def test_clasifica(self, nombre, esperado):
        assert _clasificar_nivel_gobierno(nombre) == esperado


class TestConsolidarProveedores:
    def test_deduplica_quedandose_con_el_anio_mas_reciente(self):
        padrones = [
            pd.DataFrame(
                [{"ruc_proveedor": "20131312955", "nombre_proveedor": "NOMBRE VIEJO",
                  "anio_padron": 2022}]
            ),
            pd.DataFrame(
                [{"ruc_proveedor": "20131312955", "nombre_proveedor": "NOMBRE NUEVO",
                  "anio_padron": 2024}]
            ),
        ]
        resultado = consolidar_proveedores(padrones)
        assert len(resultado) == 1
        assert resultado.iloc[0]["nombre_proveedor"] == "NOMBRE NUEVO"

    def test_sin_padrones_devuelve_vacio(self):
        assert consolidar_proveedores([]).empty
