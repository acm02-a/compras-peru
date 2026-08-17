"""Configuracion central: rutas, fuentes de datos y parametros del pipeline.

Las fuentes apuntan a los acortadores oficiales del portal CONOSCE en vez de a
las URLs finales. El Estado versiona los archivos (el CSV de sancionados va por
la version 263 al momento de escribir esto) y las URLs directas se rompen en
cada publicacion; los acortadores siempre redirigen a la ultima version.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# --------------------------------------------------------------------------- #
# Rutas
# --------------------------------------------------------------------------- #

RAIZ = Path(__file__).resolve().parents[2]
DIR_DATOS = RAIZ / "data"
DIR_CRUDO = DIR_DATOS / "raw"
DIR_EXPORTS = DIR_DATOS / "exports"
DIR_SQL = RAIZ / "sql"
DIR_DOCS = RAIZ / "docs"

# El warehouse se reconstruye desde cero en cada build, por eso no se versiona.
RUTA_WAREHOUSE = DIR_DATOS / "compras.duckdb"


def _anios_desde_entorno() -> tuple[int, ...]:
    """Permite acotar los anios en CI (COMPRAS_ANIOS=2024,2025) sin tocar codigo."""
    crudo = os.environ.get("COMPRAS_ANIOS", "").strip()
    if not crudo:
        return ANIOS_DISPONIBLES
    anios = tuple(int(a) for a in crudo.replace(" ", "").split(",") if a)
    return anios or ANIOS_DISPONIBLES


# CONOSCE publica un archivo de contratos por anio. 2018 es el primero disponible.
ANIOS_DISPONIBLES: tuple[int, ...] = (2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025)


@dataclass(frozen=True)
class Fuente:
    """Un archivo descargable del portal de datos abiertos."""

    nombre: str
    url: str
    formato: str  # "xlsx" | "csv"
    descripcion: str

    @property
    def archivo(self) -> Path:
        return DIR_CRUDO / f"{self.nombre}.{self.formato}"


def fuentes_contratos(anios: tuple[int, ...] | None = None) -> list[Fuente]:
    """Un contrato por anio: la tabla de hechos principal."""
    anios = anios or _anios_desde_entorno()
    return [
        Fuente(
            nombre=f"contratos_{anio}",
            url=f"https://tinyurl.com/conoscecontratos{anio}",
            formato="xlsx",
            descripcion=f"Contratos suscritos y registrados en SEACE durante {anio}",
        )
        for anio in anios
    ]


def fuentes_proveedores(anios: tuple[int, ...] | None = None) -> list[Fuente]:
    """Padron de proveedores por anio.

    Los contratos solo traen el identificador del contratista, nunca su nombre.
    Este padron es la unica forma de saber a quien se le adjudico. Se cargan
    varios anios y se deduplica por RUC porque el padron de un anio solo
    contiene a los proveedores con registro vigente en ese anio.
    """
    anios = anios or _anios_desde_entorno()
    return [
        Fuente(
            nombre=f"proveedores_{anio}",
            url=f"https://tinyurl.com/conosceproveedores{anio}",
            formato="xlsx",
            descripcion=f"Padron de proveedores con registro vigente en {anio}",
        )
        for anio in anios
    ]


#: Catalogos y registros de riesgo. No estan particionados por anio.
FUENTES_MAESTRAS: tuple[Fuente, ...] = (
    Fuente(
        nombre="entidades",
        url="https://tinyurl.com/CONOSCEENTIDADCONTRATANEW",
        formato="csv",
        descripcion="Entidades del Estado registradas como contratantes, con ubigeo",
    ),
    Fuente(
        nombre="sancionados",
        url="https://tinyurl.com/CONOSCESANCIONINHABILITANEW",
        formato="csv",
        descripcion="Proveedores con inhabilitacion vigente para contratar con el Estado",
    ),
    Fuente(
        nombre="penalidades",
        url="https://tinyurl.com/CONOSCEPENALIDADNEW",
        formato="csv",
        descripcion="Penalidades aplicadas a contratistas por mora u otras causales",
    ),
)

# Los CSV del portal vienen delimitados por pipe y codificados en cp1252.
CSV_SEPARADOR = "|"
CSV_ENCODING = "cp1252"

# --------------------------------------------------------------------------- #
# Reglas de negocio
# --------------------------------------------------------------------------- #

#: El portal reporta la misma moneda con dos etiquetas historicas.
ALIAS_MONEDA = {
    "Soles": "PEN",
    "Nuevos Soles": "PEN",
    "Dolar Norteamericano": "USD",
    "Dólar Norteamericano": "USD",
    "Euro": "EUR",
}

#: Tipo de cambio de referencia para expresar todo en soles. Es un supuesto
#: explicito del proyecto, no un dato del portal: CONOSCE publica el monto en la
#: moneda del contrato pero no el tipo de cambio de la fecha de suscripcion.
TIPO_CAMBIO_REFERENCIA = {"PEN": 1.0, "USD": 3.75, "EUR": 4.05}

#: Un contrato por debajo de este monto suele ser una regularizacion o un error
#: de digitacion; se marca en calidad pero no se elimina.
MONTO_MINIMO_RAZONABLE = 100.0

#: 8 UIT es el umbral por debajo del cual una compra no requiere procedimiento
#: de seleccion; sirve como referencia al leer los montos.
UIT_2025 = 5350.0


def asegurar_directorios() -> None:
    for d in (DIR_CRUDO, DIR_EXPORTS, DIR_DOCS):
        d.mkdir(parents=True, exist_ok=True)
