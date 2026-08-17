"""Tablero de compras publicas del Peru.

Se alimenta de los Parquet versionados en `data/exports/`, no del warehouse: asi
arranca recien clonado el repo, sin descargar nada del portal.

    streamlit run app/dashboard.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from compras_peru.export import cargar_mart  # noqa: E402

st.set_page_config(page_title="Compras publicas del Peru", page_icon="■", layout="wide")

COLOR_BASE = "#1f4e79"
COLOR_ALERTA = "#c1440e"
ESCALA_RIESGO = alt.Scale(scheme="orangered")


@st.cache_data
def cargar(nombre: str) -> pd.DataFrame:
    return cargar_mart(nombre)


def formato_soles(valor: float) -> str:
    """Los montos van en miles de millones: mostrarlos crudos no se lee."""
    if pd.isna(valor):
        return "s/d"
    if abs(valor) >= 1e9:
        return f"S/ {valor / 1e9:,.1f} MM"
    if abs(valor) >= 1e6:
        return f"S/ {valor / 1e6:,.1f} M"
    return f"S/ {valor:,.0f}"


try:
    resumen = cargar("mart_resumen_anual")
    riesgo_entidad = cargar("mart_riesgo_entidad")
    concentracion = cargar("mart_concentracion")
    departamento = cargar("mart_departamento")
    entidad_anio = cargar("mart_entidad_anio")
    proveedores = cargar("mart_proveedor")
    # Truncado a los 20 000 contratos de mayor riesgo: sirve para el detalle
    # navegable, nunca para calcular un total.
    contratos = cargar("mart_contrato_riesgo")
except FileNotFoundError as exc:
    st.error(str(exc))
    st.stop()


# --------------------------------------------------------------------------- #
# Filtros
# --------------------------------------------------------------------------- #

st.sidebar.title("Filtros")

anios = sorted(a for a in resumen["anio"].dropna().unique())
rango = st.sidebar.select_slider(
    "Anio de suscripcion",
    options=anios,
    value=(anios[0], anios[-1]) if len(anios) > 1 else (anios[0], anios[0]),
)
anio_min, anio_max = rango

deptos = ["Todos", *sorted(riesgo_entidad["departamento"].dropna().unique())]
depto = st.sidebar.selectbox("Departamento", deptos)

niveles = ["Todos", *sorted(riesgo_entidad["nivel_gobierno"].dropna().unique())]
nivel = st.sidebar.selectbox("Nivel de gobierno", niveles)


def filtrar_entidades(df: pd.DataFrame) -> pd.DataFrame:
    if depto != "Todos" and "departamento" in df:
        df = df[df["departamento"] == depto]
    if nivel != "Todos" and "nivel_gobierno" in df:
        df = df[df["nivel_gobierno"] == nivel]
    return df


resumen_f = resumen[(resumen["anio"] >= anio_min) & (resumen["anio"] <= anio_max)]
contratos_f = filtrar_entidades(
    contratos[
        (contratos["anio_suscripcion"] >= anio_min) & (contratos["anio_suscripcion"] <= anio_max)
    ]
)
riesgo_f = filtrar_entidades(riesgo_entidad)
entidad_f = filtrar_entidades(
    entidad_anio[(entidad_anio["anio"] >= anio_min) & (entidad_anio["anio"] <= anio_max)]
)

#: Con filtros de entidad activos, los totales por anio dejan de servir y hay
#: que recalcularlos sobre el subconjunto de entidades seleccionado.
hay_filtro_entidad = depto != "Todos" or nivel != "Todos"
depto_f = departamento[
    (departamento["anio"] >= anio_min) & (departamento["anio"] <= anio_max)
]
if depto != "Todos":
    depto_f = depto_f[depto_f["departamento"] == depto]


# --------------------------------------------------------------------------- #
# Cabecera
# --------------------------------------------------------------------------- #

st.title("Compras publicas del Peru")
st.caption(
    f"Contratos suscritos entre {anio_min} y {anio_max}, registrados en SEACE. "
    "Fuente: portal CONOSCE (OECE, ex-OSCE)."
)

col1, col2, col3, col4 = st.columns(4)

if hay_filtro_entidad:
    total_contratos = int(entidad_f["contratos"].sum())
    total_monto = float(entidad_f["monto_pen"].sum())
    # Con filtro de entidad, el conteo de banderas sale del detalle, que esta
    # truncado: se marca como minimo en vez de darlo por exacto.
    banderas_txt = f"{int((contratos_f['banderas_activas'] > 0).sum()):,}+"
    ayuda_banderas = (
        "Con filtros activos el conteo sale del detalle exportado (20 000 contratos "
        "de mayor riesgo), asi que es un minimo."
    )
else:
    total_contratos = int(resumen_f["contratos"].sum())
    total_monto = float(resumen_f["monto_pen"].sum())
    banderas_txt = f"{int(resumen_f['contratos_con_bandera'].sum()):,}"
    ayuda_banderas = (
        "Contratos con al menos una senal de alerta. No implica irregularidad probada."
    )

col1.metric("Contratos", f"{total_contratos:,}")
col2.metric("Monto adjudicado", formato_soles(total_monto))
col3.metric("Entidades", f"{int(entidad_f['codigo_entidad'].nunique()):,}")
col4.metric("Con bandera roja", banderas_txt, help=ayuda_banderas)

st.divider()


# --------------------------------------------------------------------------- #
# Evolucion
# --------------------------------------------------------------------------- #

st.subheader("Evolucion anual")

if anio_min <= 2020 < anio_max:
    st.warning(
        "**La serie se rompe en 2021.** Hasta 2020 el portal publicaba tambien compras "
        "menores; desde 2021 solo contratos de procedimientos de seleccion. Los montos son "
        "comparables entre anios, pero los conteos de contratos no lo son a traves de 2021."
    )

izq, der = st.columns(2)

with izq:
    serie = resumen_f.assign(monto_mm=resumen_f["monto_pen"] / 1e9)
    grafico = (
        alt.Chart(serie)
        .mark_bar(color=COLOR_BASE)
        .encode(
            x=alt.X("anio:O", title="Anio"),
            y=alt.Y("monto_mm:Q", title="Miles de millones de soles"),
            tooltip=[
                alt.Tooltip("anio:O", title="Anio"),
                alt.Tooltip("monto_mm:Q", title="Monto (MM S/)", format=",.2f"),
                alt.Tooltip("contratos:Q", title="Contratos", format=","),
            ],
        )
        .properties(height=280, title="Monto adjudicado por anio")
    )
    st.altair_chart(grafico, use_container_width=True)

with der:
    serie2 = resumen_f.assign(pct=resumen_f["pct_monto_cierre_anio"] * 100)
    grafico2 = (
        alt.Chart(serie2)
        .mark_line(point=True, color=COLOR_ALERTA)
        .encode(
            x=alt.X("anio:O", title="Anio"),
            y=alt.Y("pct:Q", title="% del monto anual", scale=alt.Scale(zero=False)),
            tooltip=[
                alt.Tooltip("anio:O", title="Anio"),
                alt.Tooltip("pct:Q", title="% en el 4to trimestre", format=".1f"),
            ],
        )
        .properties(height=280, title="Concentracion del gasto en el cierre del anio")
    )
    st.altair_chart(grafico2, use_container_width=True)
    st.caption(
        "El presupuesto publico peruano se ejecuta a fin de anio. Un porcentaje alto "
        "indica compras apuradas contra el cierre presupuestal."
    )


# --------------------------------------------------------------------------- #
# Ranking de riesgo
# --------------------------------------------------------------------------- #

st.subheader("Entidades por indice de riesgo")
st.caption(
    "El indice combina cinco senales verificables (proveedor inhabilitado, contrato "
    "resuelto, adicionales excesivos, publicacion tardia y concentracion de proveedores). "
    "Es un criterio de priorizacion para auditar, no una acusacion."
)

top_n = st.slider("Cuantas entidades mostrar", 5, 40, 15)
ranking = riesgo_f.nlargest(top_n, "indice_riesgo")

barra = (
    alt.Chart(ranking)
    .mark_bar()
    .encode(
        y=alt.Y("nombre_entidad:N", sort="-x", title=None),
        x=alt.X("indice_riesgo:Q", title="Indice de riesgo (0-100)"),
        color=alt.Color("indice_riesgo:Q", scale=ESCALA_RIESGO, legend=None),
        tooltip=[
            alt.Tooltip("nombre_entidad:N", title="Entidad"),
            alt.Tooltip("departamento:N", title="Departamento"),
            alt.Tooltip("indice_riesgo:Q", title="Indice", format=".1f"),
            alt.Tooltip("contratos:Q", title="Contratos", format=","),
            alt.Tooltip("monto_pen:Q", title="Monto S/", format=",.0f"),
            alt.Tooltip("n_inhabilitado:Q", title="Con proveedor inhabilitado"),
            alt.Tooltip("n_resuelto:Q", title="Resueltos"),
        ],
    )
    .properties(height=max(280, top_n * 22))
)
st.altair_chart(barra, use_container_width=True)

with st.expander("Ver el detalle en tabla"):
    st.dataframe(
        ranking[
            [
                "nombre_entidad", "departamento", "nivel_gobierno", "indice_riesgo",
                "contratos", "monto_pen", "pct_inhabilitado", "pct_resuelto",
                "pct_adicional_excesivo", "hhi_reciente",
            ]
        ].rename(
            columns={
                "nombre_entidad": "Entidad", "departamento": "Departamento",
                "nivel_gobierno": "Nivel", "indice_riesgo": "Indice",
                "contratos": "Contratos", "monto_pen": "Monto S/",
                "pct_inhabilitado": "% inhabilitado", "pct_resuelto": "% resuelto",
                "pct_adicional_excesivo": "% adicional alto", "hhi_reciente": "HHI",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )


# --------------------------------------------------------------------------- #
# Banderas rojas
# --------------------------------------------------------------------------- #

st.subheader("Banderas rojas encontradas")

st.caption(
    "Conteos sobre los 20 000 contratos de mayor riesgo que se publican en el repositorio. "
    "Los totales del dataset completo estan en las tarjetas de arriba."
)

banderas = {
    "proveedor_inhabilitado": "Adjudicado a proveedor inhabilitado ese dia",
    "contrato_resuelto": "Contrato resuelto o anulado",
    "adicional_excesivo": "Adicionales sobre 30% del monto",
    "muy_modificado": "Cuatro o mas modificaciones",
    "proveedor_con_antecedentes": "Proveedor con penalidades previas",
    "publicacion_tardia": "Publicado 90+ dias despues de firmar",
    "contratista_no_identificable": "Contratista sin RUC identificable",
}
conteos = pd.DataFrame(
    [
        {"bandera": etiqueta, "contratos": int(contratos_f[col].sum())}
        for col, etiqueta in banderas.items()
        if col in contratos_f
    ]
).sort_values("contratos", ascending=False)

st.altair_chart(
    alt.Chart(conteos)
    .mark_bar(color=COLOR_ALERTA)
    .encode(
        y=alt.Y("bandera:N", sort="-x", title=None),
        x=alt.X("contratos:Q", title="Contratos"),
        tooltip=["bandera:N", alt.Tooltip("contratos:Q", format=",")],
    )
    .properties(height=240),
    use_container_width=True,
)

st.markdown("**Contratos con mayor puntaje de riesgo**")
detalle = contratos_f.nlargest(25, "puntaje_riesgo")[
    [
        "codigo_contrato", "fecha_suscripcion", "nombre_entidad", "nombre_proveedor",
        "objeto", "monto_pen", "puntaje_riesgo", "banderas_activas",
    ]
].rename(
    columns={
        "codigo_contrato": "Contrato", "fecha_suscripcion": "Suscrito",
        "nombre_entidad": "Entidad", "nombre_proveedor": "Proveedor",
        "objeto": "Objeto", "monto_pen": "Monto S/",
        "puntaje_riesgo": "Puntaje", "banderas_activas": "Banderas",
    }
)
st.dataframe(detalle, use_container_width=True, hide_index=True)


# --------------------------------------------------------------------------- #
# Geografia y concentracion
# --------------------------------------------------------------------------- #

st.subheader("Por departamento")
izq2, der2 = st.columns(2)

agg_depto = (
    depto_f.groupby("departamento", as_index=False)
    .agg(
        monto_pen=("monto_pen", "sum"),
        contratos=("contratos", "sum"),
        pct_local=("pct_proveedor_local", "mean"),
    )
    .sort_values("monto_pen", ascending=False)
)

with izq2:
    st.altair_chart(
        alt.Chart(agg_depto.head(15).assign(monto_mm=lambda d: d.monto_pen / 1e9))
        .mark_bar(color=COLOR_BASE)
        .encode(
            y=alt.Y("departamento:N", sort="-x", title=None),
            x=alt.X("monto_mm:Q", title="Miles de millones de soles"),
            tooltip=[
                "departamento:N",
                alt.Tooltip("monto_mm:Q", title="Monto (MM S/)", format=",.2f"),
                alt.Tooltip("contratos:Q", format=","),
            ],
        )
        .properties(height=380, title="Monto adjudicado"),
        use_container_width=True,
    )

with der2:
    st.altair_chart(
        alt.Chart(agg_depto.dropna(subset=["pct_local"]).head(15))
        .mark_bar(color="#2d6a4f")
        .encode(
            y=alt.Y("departamento:N", sort="-x", title=None),
            x=alt.X("pct_local:Q", title="% de contratos a proveedor de la misma region"),
            tooltip=["departamento:N", alt.Tooltip("pct_local:Q", format=".1f")],
        )
        .properties(height=380, title="Cuanto se queda en la region"),
        use_container_width=True,
    )
    st.caption(
        "Calculado solo sobre proveedores presentes en el padron del RNP, "
        "que es la unica fuente con su ubicacion."
    )


st.subheader("Proveedores")
prov_f = proveedores.nlargest(20, "monto_pen")[
    [
        "nombre_proveedor", "contratos", "entidades", "monto_pen",
        "pct_entidad_principal", "nombre_entidad_principal",
        "penalidades", "sanciones_historicas",
    ]
].rename(
    columns={
        "nombre_proveedor": "Proveedor", "contratos": "Contratos",
        "entidades": "Entidades", "monto_pen": "Monto S/",
        "pct_entidad_principal": "% de su mayor cliente",
        "nombre_entidad_principal": "Mayor cliente",
        "penalidades": "Penalidades", "sanciones_historicas": "Sanciones",
    }
)
st.dataframe(prov_f, use_container_width=True, hide_index=True)
st.caption(
    "'% de su mayor cliente' mide dependencia: un proveedor que factura casi todo "
    "a una sola entidad publica tiene un perfil distinto al que trabaja con muchas."
)

st.divider()
st.caption(
    "Datos abiertos del portal CONOSCE. Las banderas son criterios de priorizacion "
    "construidos sobre datos publicos: ninguna prueba por si sola una irregularidad."
)
