"""Tests de calidad de datos sobre el warehouse ya construido.

La idea es la de dbt: cada test es una consulta que devuelve las filas que
*incumplen* una regla. Cero filas es aprobar. Las reglas se declaran en un solo
lugar (`CHECKS`) para que agregar una nueva sea una linea, no una funcion.

La separacion entre ERROR y AVISO importa: un ERROR significa que el modelo esta
mal construido y los numeros no se pueden publicar. Un AVISO significa que el
dato de origen viene sucio, lo cual es informacion util sobre el Estado peruano,
no un fallo del pipeline. Por eso el CI solo se cae con los ERROR.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

import duckdb

log = logging.getLogger(__name__)

ERROR = "ERROR"
AVISO = "AVISO"


@dataclass(frozen=True)
class Check:
    """Una regla. `sql` debe devolver las filas que la incumplen."""

    nombre: str
    tabla: str
    sql: str
    severidad: str = ERROR
    descripcion: str = ""


@dataclass
class Resultado:
    check: Check
    filas_fallidas: int
    muestra: list[dict] = field(default_factory=list)

    @property
    def aprobado(self) -> bool:
        return self.filas_fallidas == 0

    @property
    def bloqueante(self) -> bool:
        return not self.aprobado and self.check.severidad == ERROR


# --------------------------------------------------------------------------- #
# Constructores de reglas comunes
# --------------------------------------------------------------------------- #


def no_nulo(tabla: str, columna: str, severidad: str = ERROR) -> Check:
    return Check(
        nombre=f"no_nulo::{tabla}.{columna}",
        tabla=tabla,
        sql=f"SELECT * FROM {tabla} WHERE {columna} IS NULL",
        severidad=severidad,
        descripcion=f"{columna} no debe tener nulos",
    )


def unico(tabla: str, columnas: str | list[str], severidad: str = ERROR) -> Check:
    """Verifica el grano de la tabla.

    Es el test que atrapa el error mas caro de un modelo dimensional: un join
    que multiplica filas sin que nadie lo note hasta que los montos no cuadran.
    """
    cols = [columnas] if isinstance(columnas, str) else columnas
    lista = ", ".join(cols)
    return Check(
        nombre=f"unico::{tabla}({lista})",
        tabla=tabla,
        sql=(
            f"SELECT {lista}, count(*) AS repeticiones FROM {tabla} "
            f"GROUP BY {lista} HAVING count(*) > 1"
        ),
        severidad=severidad,
        descripcion=f"{lista} debe identificar una sola fila de {tabla}",
    )


def relacion(
    tabla: str, columna: str, tabla_ref: str, columna_ref: str, severidad: str = ERROR
) -> Check:
    """Integridad referencial: toda FK debe existir en la dimension."""
    return Check(
        nombre=f"relacion::{tabla}.{columna}->{tabla_ref}.{columna_ref}",
        tabla=tabla,
        sql=(
            f"SELECT t.* FROM {tabla} t "
            f"LEFT JOIN {tabla_ref} r ON r.{columna_ref} = t.{columna} "
            f"WHERE t.{columna} IS NOT NULL AND r.{columna_ref} IS NULL"
        ),
        severidad=severidad,
        descripcion=f"{tabla}.{columna} debe existir en {tabla_ref}",
    )


def valores_aceptados(
    tabla: str, columna: str, valores: list[str], severidad: str = ERROR
) -> Check:
    lista = ", ".join(f"'{v}'" for v in valores)
    return Check(
        nombre=f"valores::{tabla}.{columna}",
        tabla=tabla,
        sql=f"SELECT DISTINCT {columna} FROM {tabla} WHERE {columna} NOT IN ({lista})",
        severidad=severidad,
        descripcion=f"{columna} solo admite {lista}",
    )


def expresion(
    nombre: str, tabla: str, condicion_invalida: str, severidad: str = ERROR, descripcion: str = ""
) -> Check:
    """Regla libre: `condicion_invalida` describe lo que NO debe pasar."""
    return Check(
        nombre=nombre,
        tabla=tabla,
        sql=f"SELECT * FROM {tabla} WHERE {condicion_invalida}",
        severidad=severidad,
        descripcion=descripcion,
    )


# --------------------------------------------------------------------------- #
# Reglas del modelo
# --------------------------------------------------------------------------- #

CHECKS: tuple[Check, ...] = (
    # --- Grano de cada tabla: lo primero que se rompe en un modelo dimensional
    unico("dim_entidad", "codigo_entidad"),
    unico("dim_proveedor", "id_contratista"),
    unico("dim_tiempo", "fecha"),
    unico("mart_proveedor", "id_contratista"),
    unico("mart_riesgo_entidad", "codigo_entidad"),
    unico("mart_resumen_anual", "anio"),
    unico("mart_concentracion", ["codigo_entidad", "anio"]),
    unico("mart_departamento", ["departamento", "anio"]),
    unico("mart_entidad_anio", ["codigo_entidad", "anio"]),
    # `fact_contrato` es grano contrato-item, no contrato: esta regla lo fija.
    # Fue la que detecto que el portal publica una fila por modificacion.
    unico("fact_contrato", ["codigo_contrato", "numero_item"]),
    unico("fact_modificacion", ["codigo_contrato", "numero_item", "secuencia"]),
    # El colapso de modificaciones tiene que haber ocurrido de verdad.
    expresion(
        "dedup_efectivo",
        "fact_contrato",
        "modificaciones < 1",
        descripcion="Todo contrato agrega al menos la fila que lo origino",
    ),
    # --- Integridad referencial
    relacion("fact_contrato", "codigo_entidad", "dim_entidad", "codigo_entidad"),
    relacion("fact_contrato", "id_contratista", "dim_proveedor", "id_contratista"),
    relacion("mart_riesgo_entidad", "codigo_entidad", "dim_entidad", "codigo_entidad"),
    # --- Campos obligatorios del modelo
    no_nulo("dim_entidad", "nombre_entidad"),
    no_nulo("dim_proveedor", "nombre_proveedor"),
    no_nulo("fact_contrato", "monto_pen"),
    no_nulo("fact_contrato", "moneda"),
    # --- Dominios cerrados
    valores_aceptados("fact_contrato", "moneda", ["PEN", "USD", "EUR", "OTRA"]),
    valores_aceptados(
        "fact_contrato", "objeto", ["OBRA", "SERVICIO", "BIEN", "CONSULTORIA", "NO DETERMINADO"]
    ),
    # --- Coherencia aritmetica del modelo (si esto falla, el bug es mio)
    expresion(
        "indice_en_rango",
        "mart_riesgo_entidad",
        "indice_riesgo < 0 OR indice_riesgo > 100",
        descripcion="El indice de riesgo esta acotado a 0-100 por construccion",
    ),
    # Los KPI del tablero salen de `mart_resumen_anual`: si sus conteos de
    # banderas se desviaran de `mart_contrato_riesgo`, el tablero mostraria
    # numeros que ninguna otra tabla respalda.
    expresion(
        "banderas_coherentes",
        "mart_resumen_anual",
        "contratos_con_bandera > contratos",
        descripcion="No puede haber mas contratos con bandera que contratos",
    ),
    expresion(
        "hhi_en_rango",
        "mart_concentracion",
        "hhi < 0 OR hhi > 10000.01",
        descripcion="El HHI esta acotado a 0-10000 por definicion",
    ),
    expresion(
        "puntaje_en_rango",
        "mart_contrato_riesgo",
        "puntaje_riesgo < 0 OR puntaje_riesgo > 100",
        descripcion="El puntaje por contrato suma como maximo 100",
    ),
    expresion(
        "pct_local_en_rango",
        "mart_departamento",
        "pct_proveedor_local < 0 OR pct_proveedor_local > 100",
        descripcion="Un porcentaje no puede salirse de 0-100",
    ),
    expresion(
        "tipo_cambio_positivo",
        "fact_contrato",
        "tipo_cambio <= 0",
        descripcion="Todo contrato debe tener un tipo de cambio aplicable",
    ),
    # --- Calidad del dato de origen: no son bugs del pipeline, son hallazgos.
    expresion(
        "origen::contratista_sin_ruc",
        "fact_contrato",
        "NOT tiene_ruc",
        severidad=AVISO,
        descripcion="El diccionario oficial define 11 digitos, pero el portal publica otros largos",
    ),
    expresion(
        "origen::ruc_digito_invalido",
        "fact_contrato",
        "tiene_ruc AND NOT ruc_valido",
        severidad=AVISO,
        descripcion="RUC de 11 digitos que no pasa el digito verificador modulo 11 de SUNAT",
    ),
    expresion(
        "origen::monto_no_positivo",
        "fact_contrato",
        "monto_no_positivo",
        severidad=AVISO,
        descripcion="Contratos registrados con monto cero o negativo",
    ),
    expresion(
        "origen::sin_fecha_suscripcion",
        "fact_contrato",
        "sin_fecha_suscripcion",
        severidad=AVISO,
        descripcion="Contratos sin fecha de suscripcion: quedan fuera de toda serie temporal",
    ),
    expresion(
        "origen::vigencia_invertida",
        "fact_contrato",
        "vigencia_invertida",
        severidad=AVISO,
        descripcion="La vigencia termina antes de empezar",
    ),
    expresion(
        "origen::entidad_sin_catalogar",
        "dim_entidad",
        "NOT en_catalogo",
        severidad=AVISO,
        descripcion="Entidad que firma contratos pero no figura en el catalogo oficial",
    ),
    expresion(
        "origen::penalidad_sin_contrato",
        "fact_penalidad",
        "NOT contrato_enlazado",
        severidad=AVISO,
        descripcion="Penalidad cuyo codigo de contrato no cruza (cambio de formato hasta 2020)",
    ),
    expresion(
        "origen::publicacion_muy_tardia",
        "fact_contrato",
        "dias_para_publicar > 365",
        severidad=AVISO,
        descripcion="Contratos publicados mas de un anio despues de firmarse",
    ),
)


def ejecutar(con: duckdb.DuckDBPyConnection, checks: tuple[Check, ...] = CHECKS) -> list[Resultado]:
    resultados = []
    for check in checks:
        conteo = con.execute(f"SELECT count(*) FROM ({check.sql})").fetchone()[0]
        muestra: list[dict] = []
        if conteo:
            filas = con.execute(f"SELECT * FROM ({check.sql}) LIMIT 3").fetchdf()
            # `json.loads(to_json())` normaliza fechas y NaN a tipos serializables.
            muestra = json.loads(filas.to_json(orient="records", date_format="iso"))
        resultados.append(Resultado(check=check, filas_fallidas=conteo, muestra=muestra))
        log.debug("%s: %d filas fallidas", check.nombre, conteo)
    return resultados


def resumen(resultados: list[Resultado]) -> str:
    lineas = []
    errores = [r for r in resultados if r.bloqueante]
    avisos = [r for r in resultados if not r.aprobado and not r.bloqueante]
    aprobados = [r for r in resultados if r.aprobado]

    lineas.append(
        f"{len(aprobados)} aprobados | {len(avisos)} avisos | {len(errores)} errores"
        f"  (de {len(resultados)} reglas)"
    )
    for r in errores:
        lineas.append(f"  ERROR {r.check.nombre}: {r.filas_fallidas:,} filas")
    for r in avisos:
        lineas.append(f"  aviso {r.check.nombre}: {r.filas_fallidas:,} filas")
    return "\n".join(lineas)


def exportar(resultados: list[Resultado], destino: Path) -> Path:
    """Guarda el reporte en JSON para que el CI o el tablero lo consuman."""
    payload = {
        "total": len(resultados),
        "aprobados": sum(r.aprobado for r in resultados),
        "errores": sum(r.bloqueante for r in resultados),
        "avisos": sum(not r.aprobado and not r.bloqueante for r in resultados),
        "resultados": [
            {**asdict(r.check), "filas_fallidas": r.filas_fallidas, "muestra": r.muestra}
            for r in resultados
        ],
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return destino


def hay_errores(resultados: list[Resultado]) -> bool:
    return any(r.bloqueante for r in resultados)
