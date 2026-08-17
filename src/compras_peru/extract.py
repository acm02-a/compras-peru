"""Descarga los archivos publicos del portal CONOSCE con cache en disco.

El portal es lento y a veces devuelve 503, asi que cada archivo se descarga una
sola vez y se reutiliza mientras exista. `forzar=True` ignora la cache.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import requests

from .config import (
    FUENTES_MAESTRAS,
    Fuente,
    asegurar_directorios,
    fuentes_contratos,
    fuentes_proveedores,
)

log = logging.getLogger(__name__)

# El portal rechaza clientes sin User-Agent de navegador.
_CABECERAS = {"User-Agent": "Mozilla/5.0 (compatible; compras-peru/1.0)"}
_TIMEOUT = (15, 300)  # (conexion, lectura) en segundos
_REINTENTOS = 3

#: Un archivo mas chico que esto casi siempre es una pagina de error del portal
#: guardada como si fuera el dataset.
_TAMANIO_MINIMO_BYTES = 10_000


class ErrorDescarga(RuntimeError):
    """La fuente no se pudo descargar o lo descargado no parece un dataset."""


@dataclass(frozen=True)
class ResultadoDescarga:
    fuente: Fuente
    bytes_escritos: int
    desde_cache: bool


def descargar(fuente: Fuente, forzar: bool = False) -> ResultadoDescarga:
    """Deja `fuente` disponible en disco y devuelve como se obtuvo."""
    asegurar_directorios()
    destino = fuente.archivo

    if destino.exists() and not forzar:
        tamanio = destino.stat().st_size
        if tamanio >= _TAMANIO_MINIMO_BYTES:
            log.info("%s: usando cache (%.1f MB)", fuente.nombre, tamanio / 1e6)
            return ResultadoDescarga(fuente, tamanio, desde_cache=True)
        log.warning("%s: cache corrupta (%d bytes), redescargando", fuente.nombre, tamanio)

    ultimo_error: Exception | None = None
    for intento in range(1, _REINTENTOS + 1):
        try:
            contenido = _pedir(fuente.url)
        except Exception as exc:  # noqa: BLE001 - se reintenta y luego se reporta
            ultimo_error = exc
            log.warning("%s: intento %d/%d fallo: %s", fuente.nombre, intento, _REINTENTOS, exc)
            continue

        if len(contenido) < _TAMANIO_MINIMO_BYTES:
            ultimo_error = ErrorDescarga(
                f"{fuente.nombre}: el portal devolvio solo {len(contenido)} bytes"
            )
            log.warning("%s", ultimo_error)
            continue

        # Escritura atomica: si el proceso muere a media descarga no queda un
        # archivo truncado que la proxima corrida tomaria como cache valida.
        temporal = destino.with_suffix(destino.suffix + ".parcial")
        temporal.write_bytes(contenido)
        temporal.replace(destino)
        log.info("%s: descargado (%.1f MB)", fuente.nombre, len(contenido) / 1e6)
        return ResultadoDescarga(fuente, len(contenido), desde_cache=False)

    raise ErrorDescarga(
        f"No se pudo descargar {fuente.nombre} desde {fuente.url}"
    ) from ultimo_error


def _pedir(url: str) -> bytes:
    respuesta = requests.get(url, headers=_CABECERAS, timeout=_TIMEOUT, allow_redirects=True)
    respuesta.raise_for_status()
    return respuesta.content


def descargar_todo(
    anios: tuple[int, ...] | None = None, forzar: bool = False
) -> list[ResultadoDescarga]:
    """Descarga contratos y proveedores por anio, mas los catalogos maestros."""
    fuentes = [*fuentes_contratos(anios), *fuentes_proveedores(anios), *FUENTES_MAESTRAS]
    resultados = []
    for fuente in fuentes:
        resultados.append(descargar(fuente, forzar=forzar))
    return resultados
