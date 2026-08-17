"""Normalizacion de los datasets crudos antes de cargarlos al warehouse.

Cada funcion `limpiar_*` recibe el archivo tal como lo publica el Estado y
devuelve un DataFrame con nombres, tipos y dominios estables. Ninguna elimina
filas por sospecha: lo dudoso se marca en una columna y `quality.py` decide.
"""

from __future__ import annotations

import logging
import re
import unicodedata

import pandas as pd

from .config import (
    ALIAS_MONEDA,
    CSV_ENCODING,
    CSV_SEPARADOR,
    TIPO_CAMBIO_REFERENCIA,
    Fuente,
)

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Utilidades de texto y llaves
# --------------------------------------------------------------------------- #


def normalizar_texto(valor: object) -> str | None:
    """Mayusculas, sin tildes y con espacios colapsados, para agrupar sin ruido.

    El portal escribe la misma entidad como "MUNICIPALIDAD DISTRITAL DE SAN
    ISIDRO", "Municipalidad Distrital de San Isidro" y con dobles espacios; sin
    esto cada variante seria una fila distinta en los rankings.
    """
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    texto = str(valor).strip()
    if not texto:
        return None
    descompuesto = unicodedata.normalize("NFKD", texto)
    sin_tildes = "".join(c for c in descompuesto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sin_tildes).upper()


def normalizar_ruc(valor: object) -> str | None:
    """Devuelve el RUC como 11 digitos, o None si no lo es."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    digitos = re.sub(r"\D", "", str(valor))
    if len(digitos) != 11:
        return None
    return digitos


def ruc_valido(ruc: object) -> bool:
    """Valida el digito verificador del RUC segun el modulo 11 de SUNAT.

    Permite medir cuanta basura trae el registro: un RUC bien formado de 11
    digitos puede seguir siendo inexistente, pero uno que falla el digito
    verificador es con certeza un error de digitacion.

    Acepta `object` a proposito: al mapear una columna, pandas entrega los
    nulos como NaN (float) y no como el None que devuelve `normalizar_ruc`.
    """
    if not isinstance(ruc, str) or len(ruc) != 11 or not ruc.isdigit():
        return False
    pesos = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    suma = sum(int(d) * p for d, p in zip(ruc[:10], pesos, strict=True))
    resto = 11 - (suma % 11)
    esperado = {10: 0, 11: 1}.get(resto, resto)
    return esperado == int(ruc[10])


#: El catalogo de entidades y el padron de proveedores escriben el mismo
#: departamento de dos formas distintas. Sin unificarlos, Callao aparece con 0%
#: de proveedores locales: no porque contrate fuera, sino porque las etiquetas
#: nunca cruzan.
_ALIAS_DEPARTAMENTO = {
    "PROVINCIA CONSTITUCIONAL DEL CALLAO": "CALLAO",
    "NO DEFINIDO": "NO DETERMINADO",
    "NO DOMICILIADO": "NO DETERMINADO",
}


def normalizar_departamento(valor: object) -> str | None:
    texto = normalizar_texto(valor)
    if texto is None:
        return None
    return _ALIAS_DEPARTAMENTO.get(texto, texto)


def _a_fecha(serie: pd.Series, formato: str | None = None) -> pd.Series:
    return pd.to_datetime(serie, format=formato, errors="coerce")


def _fecha_compacta(serie: pd.Series) -> pd.Series:
    """Convierte enteros tipo 19980806 (AAAAMMDD) a fecha."""
    texto = serie.astype("string").str.replace(r"\.0$", "", regex=True).str.strip()
    return pd.to_datetime(texto, format="%Y%m%d", errors="coerce")


def _leer_csv_portal(fuente: Fuente) -> pd.DataFrame:
    """Lee un CSV del portal: pipe, cp1252 y filas rotas por comillas sueltas.

    Varias filas traen una comilla doble sin cerrar dentro del texto libre y
    rompen el parser en modo estricto. Se leen sin caracter de quoting, que es
    lo unico que atraviesa el archivo completo sin descartar filas validas.
    """
    df = pd.read_csv(
        fuente.archivo,
        sep=CSV_SEPARADOR,
        encoding=CSV_ENCODING,
        engine="python",
        quoting=3,  # csv.QUOTE_NONE: el archivo no usa comillas como delimitador
        on_bad_lines="warn",
        dtype="string",
    )
    df.columns = [str(c).strip() for c in df.columns]
    return df


# --------------------------------------------------------------------------- #
# Contratos (tabla de hechos)
# --------------------------------------------------------------------------- #

COLUMNAS_CONTRATO = {
    "codigoentidad": "codigo_entidad",
    "codigoconvocatoria": "codigo_convocatoria",
    "descripcion_proceso": "descripcion",
    "codigo_contrato": "codigo_contrato",
    "num_contrato": "numero_contrato",
    "num_item": "numero_item",
    "tieneresolucion": "resolucion_cruda",
    "monto_contratado_total": "monto_total",
    "monto_contratado_item": "monto_item",
    "monto_adicional": "monto_adicional",
    "monto_reduccion": "monto_reduccion",
    "monto_prorroga": "monto_prorroga",
    "monto_complementario": "monto_complementario",
    "moneda": "moneda_original",
    "ruc_contratista": "ruc_contratista",
    "fecha_publicacion_contrato": "fecha_publicacion",
    "fecha_suscripcion_contrato": "fecha_suscripcion",
    "fecha_vigencia_inicial": "fecha_inicio",
    "fecha_vigencia_final": "fecha_fin",
    "fecha_vigencia_fin_actualizada": "fecha_fin_actualizada",
}

_COLUMNAS_MONTO = (
    "monto_total",
    "monto_item",
    "monto_adicional",
    "monto_reduccion",
    "monto_prorroga",
    "monto_complementario",
)


def limpiar_contratos(fuente: Fuente, anio: int) -> pd.DataFrame:
    """Normaliza un archivo anual de contratos."""
    crudo = pd.read_excel(fuente.archivo)
    crudo.columns = [str(c).strip().lower() for c in crudo.columns]

    faltantes = set(COLUMNAS_CONTRATO) - set(crudo.columns)
    if faltantes:
        raise ValueError(f"{fuente.nombre}: faltan columnas esperadas {sorted(faltantes)}")

    df = crudo[list(COLUMNAS_CONTRATO)].rename(columns=COLUMNAS_CONTRATO).copy()
    df["anio_archivo"] = anio

    for col in _COLUMNAS_MONTO:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    for col in ("fecha_publicacion", "fecha_suscripcion", "fecha_inicio", "fecha_fin",
                "fecha_fin_actualizada"):
        df[col] = _a_fecha(df[col])

    # El identificador del contratista se guarda en dos columnas a proposito.
    # El diccionario oficial dice que son 11 digitos (RUC nacional, o codigo de
    # extranjero que empieza en 99), pero entre 35% y 40% de las filas de cada
    # anio traen identificadores de 5 a 10 digitos que el diccionario no
    # contempla. Descartarlos borraria cuatro de cada diez contratos, asi que se
    # conserva el valor crudo en `id_contratista` y solo se promueve a
    # `ruc_contratista` lo que de verdad es un RUC.
    df["id_contratista"] = (
        df["ruc_contratista"].astype("string").str.replace(r"\D", "", regex=True).replace("", None)
    )
    df["ruc_contratista"] = df["id_contratista"].map(normalizar_ruc)
    df["tiene_ruc"] = df["ruc_contratista"].notna()
    df["ruc_valido"] = df["ruc_contratista"].map(ruc_valido)
    df["contratista_extranjero"] = df["ruc_contratista"].fillna("").str.startswith("99")

    # El portal marca "SI" o deja el campo vacio; no hay un "NO" explicito.
    df["tiene_resolucion"] = df["resolucion_cruda"].map(normalizar_texto).eq("SI")

    df["descripcion"] = df["descripcion"].map(normalizar_texto)
    df["codigo_entidad"] = pd.to_numeric(df["codigo_entidad"], errors="coerce").astype("Int64")
    df["codigo_contrato"] = pd.to_numeric(df["codigo_contrato"], errors="coerce").astype("Int64")

    # "Soles" y "Nuevos Soles" son la misma moneda con dos etiquetas historicas.
    df["moneda"] = df["moneda_original"].map(ALIAS_MONEDA).fillna("OTRA")
    df["tipo_cambio"] = df["moneda"].map(TIPO_CAMBIO_REFERENCIA).fillna(1.0)

    # Los montos derivados (monto_pen, ratios) NO se calculan aqui: el archivo
    # trae varias filas por contrato, una por modificacion, y cualquier calculo
    # a nivel de fila se contaria varias veces. Se hacen en 05_fact_contrato.sql,
    # despues de colapsar el grupo. Ver 04_fact_modificacion.sql.

    df["objeto"] = df["descripcion"].map(_clasificar_objeto)

    # Un contrato se firma y despues se publica en SEACE (asi ocurre en el 94%
    # de los casos). La brecha entre ambas fechas mide cuanto tarda la entidad
    # en transparentar lo que ya firmo: es una metrica de transparencia, no un
    # error de datos. Negativa significa que se publico antes de suscribir.
    df["dias_para_publicar"] = (df["fecha_publicacion"] - df["fecha_suscripcion"]).dt.days

    df["duracion_dias"] = (df["fecha_fin_actualizada"] - df["fecha_inicio"]).dt.days

    df = df.drop(columns=["moneda_original", "resolucion_cruda"])
    log.info("contratos %s: %d filas limpias", anio, len(df))
    return df


_PATRONES_OBJETO = (
    # CONSULTORIA va primero a proposito: "SUPERVISION DE LA OBRA DE
    # SANEAMIENTO" es una consultoria de obra, no una obra. Si OBRA se evaluara
    # antes, toda supervision y todo expediente tecnico caerian mal clasificados
    # solo por mencionar la obra sobre la que trabajan.
    ("CONSULTORIA", re.compile(r"\b(CONSULTORIA|SUPERVISION|EXPEDIENTE TECNICO|ESTUDIO)")),
    ("OBRA", re.compile(r"\b(OBRA|CONSTRUCCION|MEJORAMIENTO|REHABILITACION|PAVIMENT)")),
    ("SERVICIO", re.compile(r"\b(SERVICIO|ALQUILER|MANTENIMIENTO|CONTRATACION DE)")),
    ("BIEN", re.compile(r"\b(ADQUISICION|SUMINISTRO|COMPRA|BIEN|EQUIPAMIENTO)")),
)


def _clasificar_objeto(descripcion: str | None) -> str:
    """Deriva el objeto contractual del texto libre.

    CONOSCE no publica el objeto en el archivo de contratos (si lo hace en el de
    penalidades), asi que se infiere por palabras clave. Es una aproximacion y
    esta declarada como tal: el orden importa porque "MEJORAMIENTO ... SERVICIO
    DE AGUA" es una obra, no un servicio.
    """
    if not descripcion:
        return "NO DETERMINADO"
    for etiqueta, patron in _PATRONES_OBJETO:
        if patron.search(descripcion):
            return etiqueta
    return "NO DETERMINADO"


# --------------------------------------------------------------------------- #
# Catalogos y registros de riesgo
# --------------------------------------------------------------------------- #


def limpiar_entidades(fuente: Fuente) -> pd.DataFrame:
    """Catalogo de entidades contratantes con su ubicacion."""
    crudo = _leer_csv_portal(fuente)
    df = pd.DataFrame(
        {
            "codigo_entidad": pd.to_numeric(crudo["CODCONSUCODE"], errors="coerce").astype("Int64"),
            "ruc_entidad": crudo["RUC"].map(normalizar_ruc),
            "nombre_entidad": crudo["NOMBRE_DE_ENTIDAD"].map(normalizar_texto),
            "departamento": crudo["DEPARTAMENTO"].map(normalizar_departamento),
            "provincia": crudo["PROVINCIA"].map(normalizar_texto),
            "distrito": crudo["DISTRITO"].map(normalizar_texto),
            "estado": crudo["ESTADO"].map(normalizar_texto),
        }
    )
    df = df.dropna(subset=["codigo_entidad"]).drop_duplicates(subset=["codigo_entidad"])
    df["nivel_gobierno"] = df["nombre_entidad"].map(_clasificar_nivel_gobierno)
    log.info("entidades: %d filas limpias", len(df))
    return df


def _clasificar_nivel_gobierno(nombre: str | None) -> str:
    if not nombre:
        return "NO DETERMINADO"
    if nombre.startswith("MUNICIPALIDAD"):
        return "LOCAL"
    if "GOBIERNO REGIONAL" in nombre or nombre.startswith("REGION "):
        return "REGIONAL"
    if any(k in nombre for k in ("MINISTERIO", "PROGRAMA NACIONAL", "INSTITUTO NACIONAL",
                                 "SUPERINTENDENCIA", "ORGANISMO")):
        return "NACIONAL"
    if any(k in nombre for k in ("HOSPITAL", "RED DE SALUD", "ESSALUD", "DIRESA")):
        return "SALUD"
    if "UNIVERSIDAD" in nombre:
        return "UNIVERSIDAD"
    return "OTRO"


COLUMNAS_PROVEEDOR = {
    "ruc proveedor": "ruc_proveedor",
    "proveedor": "nombre_proveedor",
    "origen": "pais_origen",
    "departamento": "departamento_proveedor",
    "provincia": "provincia_proveedor",
    "distrito": "distrito_proveedor",
    "registro": "tipo_registro",
}


def limpiar_proveedores(fuente: Fuente, anio: int) -> pd.DataFrame:
    """Padron anual de proveedores del RNP."""
    crudo = pd.read_excel(fuente.archivo)
    crudo.columns = [str(c).strip().lower() for c in crudo.columns]

    faltantes = set(COLUMNAS_PROVEEDOR) - set(crudo.columns)
    if faltantes:
        raise ValueError(f"{fuente.nombre}: faltan columnas esperadas {sorted(faltantes)}")

    df = crudo[list(COLUMNAS_PROVEEDOR)].rename(columns=COLUMNAS_PROVEEDOR).copy()
    df["ruc_proveedor"] = df["ruc_proveedor"].map(normalizar_ruc)
    for col in ("nombre_proveedor", "pais_origen", "provincia_proveedor",
                "distrito_proveedor", "tipo_registro"):
        df[col] = df[col].map(normalizar_texto)
    df["departamento_proveedor"] = df["departamento_proveedor"].map(normalizar_departamento)
    df["anio_padron"] = anio
    df = df.dropna(subset=["ruc_proveedor"])
    log.info("proveedores %s: %d filas limpias", anio, len(df))
    return df


def consolidar_proveedores(padrones: list[pd.DataFrame]) -> pd.DataFrame:
    """Une los padrones anuales dejando una fila por RUC.

    Se conserva el registro del anio mas reciente en que aparecio el proveedor,
    porque razon social y ubicacion pueden cambiar entre anios.
    """
    if not padrones:
        return pd.DataFrame(columns=[*COLUMNAS_PROVEEDOR.values(), "anio_padron"])
    todos = pd.concat(padrones, ignore_index=True)
    todos = todos.sort_values("anio_padron", ascending=False)
    consolidado = todos.drop_duplicates(subset=["ruc_proveedor"], keep="first")
    log.info("proveedores consolidados: %d unicos de %d filas", len(consolidado), len(todos))
    return consolidado.reset_index(drop=True)


def limpiar_sancionados(fuente: Fuente) -> pd.DataFrame:
    """Proveedores con inhabilitacion. Una fila por sancion, no por proveedor."""
    crudo = _leer_csv_portal(fuente)
    df = pd.DataFrame(
        {
            "ruc_proveedor": crudo["RUC"].map(normalizar_ruc),
            "nombre_proveedor": crudo["NOMBRE_RAZONODENOMINACIONSOCIAL"].map(normalizar_texto),
            "fecha_inicio_sancion": _fecha_compacta(crudo["FECHA_INICIO"]),
            "fecha_fin_sancion": _fecha_compacta(crudo["FECHA_FIN"]),
            "numero_resolucion": crudo["NUMERO_RESOLUCION"].map(normalizar_texto),
            "motivo_sancion": crudo["DE_MOTIVO_INFRACCION"].map(normalizar_texto),
        }
    )
    df = df.dropna(subset=["ruc_proveedor", "fecha_inicio_sancion"])

    # Sin fecha de fin la sancion sigue corriendo; se representa con una fecha
    # lejana para que las comparaciones de rango no tengan que tratar nulos.
    df["sancion_abierta"] = df["fecha_fin_sancion"].isna()
    df["fecha_fin_sancion"] = df["fecha_fin_sancion"].fillna(pd.Timestamp("2099-12-31"))
    log.info("sancionados: %d filas limpias", len(df))
    return df


def limpiar_penalidades(fuente: Fuente) -> pd.DataFrame:
    """Penalidades aplicadas. Enlaza con contratos por codigo de contrato."""
    crudo = _leer_csv_portal(fuente)
    df = pd.DataFrame(
        {
            "codigo_contrato": pd.to_numeric(crudo["ID CONTRATO"], errors="coerce").astype("Int64"),
            "ruc_proveedor": crudo["RUC CONTRATISTA"].map(normalizar_ruc),
            "tipo_penalidad": crudo["TIPO PENALIDAD"].map(normalizar_texto),
            "objeto_contrato": crudo["OBJETO CONTRATO"].map(normalizar_texto),
            "nombre_entidad": crudo["ENTIDAD CONTRATANTE"].map(normalizar_texto),
            "fecha_penalidad": _a_fecha(crudo["FECHA PENALIDAD"], formato="%d/%m/%y"),
            "motivo_penalidad": crudo["DESCRIPCION/MOTIVO"].map(normalizar_texto),
            "monto_penalidad": pd.to_numeric(crudo["MONTO"], errors="coerce"),
        }
    )
    df = df.dropna(subset=["ruc_proveedor"])
    df["monto_penalidad"] = df["monto_penalidad"].fillna(0.0)
    log.info("penalidades: %d filas limpias", len(df))
    return df
