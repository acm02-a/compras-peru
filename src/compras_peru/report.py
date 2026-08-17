"""Genera un reporte HTML estatico con los hallazgos del pipeline.

Existe por una razon concreta: el tablero de Streamlit necesita que alguien lo
ejecute, y quien revisa un repositorio no va a instalar nada. Este HTML se
publica en GitHub Pages desde el CI y se abre con un clic.

Los graficos son SVG generados a mano, sin librerias de ploteo, para que el
archivo sea autocontenido y no arrastre dependencias solo para dibujar barras.
"""

from __future__ import annotations

import html
import logging
from datetime import date
from pathlib import Path

import duckdb

from . import quality
from .config import DIR_DOCS

log = logging.getLogger(__name__)

ANCHO = 720
COLOR_BASE = "#2563eb"
COLOR_ALERTA = "#dc2626"


def _fmt_soles(valor: float | None) -> str:
    if valor is None:
        return "s/d"
    if abs(valor) >= 1e9:
        return f"S/ {valor / 1e9:,.1f} MM"
    if abs(valor) >= 1e6:
        return f"S/ {valor / 1e6:,.1f} M"
    return f"S/ {valor:,.0f}"


def _fmt_num(valor) -> str:
    return f"{int(valor):,}" if valor is not None else "s/d"


def _fmt_medida(valor: float) -> str:
    """Los conteos se muestran enteros; las magnitudes con un decimal."""
    return f"{valor:,.0f}" if float(valor).is_integer() else f"{valor:,.1f}"


def _esc(texto) -> str:
    return html.escape(str(texto))


# --------------------------------------------------------------------------- #
# Graficos SVG
# --------------------------------------------------------------------------- #


def _barras_horizontales(
    filas: list[tuple[str, float]], sufijo: str = "", color: str = COLOR_BASE
) -> str:
    """Barras horizontales con la etiqueta arriba de cada barra."""
    if not filas:
        return "<p class='vacio'>Sin datos</p>"

    alto_fila, pad = 42, 4
    maximo = max(v for _, v in filas) or 1
    alto = len(filas) * alto_fila + pad
    partes = [
        f"<svg viewBox='0 0 {ANCHO} {alto}' role='img' width='100%' height='{alto}'>"
    ]
    for i, (etiqueta, valor) in enumerate(filas):
        y = i * alto_fila + pad
        ancho_barra = max(2, (valor / maximo) * (ANCHO - 130))
        partes.append(
            f"<text x='0' y='{y + 12}' class='svg-lab'>{_esc(etiqueta)}</text>"
            f"<rect x='0' y='{y + 18}' width='{ancho_barra:.1f}' height='14' "
            f"rx='3' fill='{color}'/>"
            f"<text x='{ancho_barra + 8:.1f}' y='{y + 30}' class='svg-val'>"
            f"{_fmt_medida(valor)}{sufijo}</text>"
        )
    partes.append("</svg>")
    return "".join(partes)


def _columnas(filas: list[tuple[str, float]], sufijo: str = "") -> str:
    """Grafico de columnas para series anuales."""
    if not filas:
        return "<p class='vacio'>Sin datos</p>"

    alto, base, pad_sup = 260, 210, 30
    maximo = max(v for _, v in filas) or 1
    ancho_col = ANCHO / len(filas)
    partes = [f"<svg viewBox='0 0 {ANCHO} {alto}' role='img' width='100%' height='{alto}'>"]
    partes.append(
        f"<line x1='0' y1='{base}' x2='{ANCHO}' y2='{base}' class='svg-eje'/>"
    )
    for i, (etiqueta, valor) in enumerate(filas):
        h = max(2, (valor / maximo) * (base - pad_sup))
        x = i * ancho_col + ancho_col * 0.2
        w = ancho_col * 0.6
        partes.append(
            f"<rect x='{x:.1f}' y='{base - h:.1f}' width='{w:.1f}' height='{h:.1f}' "
            f"rx='3' fill='{COLOR_BASE}'/>"
            f"<text x='{x + w / 2:.1f}' y='{base - h - 6:.1f}' class='svg-val' "
            f"text-anchor='middle'>{valor:,.1f}{sufijo}</text>"
            f"<text x='{x + w / 2:.1f}' y='{base + 18}' class='svg-lab' "
            f"text-anchor='middle'>{_esc(etiqueta)}</text>"
        )
    partes.append("</svg>")
    return "".join(partes)


def _tabla(encabezados: list[str], filas: list[list[str]]) -> str:
    th = "".join(f"<th>{_esc(h)}</th>" for h in encabezados)
    tr = "".join(
        "<tr>" + "".join(f"<td>{_esc(c)}</td>" for c in fila) + "</tr>" for fila in filas
    )
    return (
        f"<div class='tabla-scroll'><table><thead><tr>{th}</tr></thead>"
        f"<tbody>{tr}</tbody></table></div>"
    )


# --------------------------------------------------------------------------- #
# Reporte
# --------------------------------------------------------------------------- #

_CSS = """
:root {
  --fondo: #ffffff; --texto: #16202c; --tenue: #5a6b7d; --linea: #e2e8f0;
  --tarjeta: #f7f9fc; --acento: #2563eb; --alerta: #dc2626;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --fondo: #0f1620; --texto: #e6edf5; --tenue: #93a4b8; --linea: #26313f;
    --tarjeta: #161f2b; --acento: #60a5fa; --alerta: #f87171;
  }
}
:root[data-theme="dark"] {
  --fondo: #0f1620; --texto: #e6edf5; --tenue: #93a4b8; --linea: #26313f;
  --tarjeta: #161f2b; --acento: #60a5fa; --alerta: #f87171;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--fondo); color: var(--texto);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  line-height: 1.6; font-size: 16px;
}
.envoltura { max-width: 860px; margin: 0 auto; padding: 48px 20px 80px; }
h1 { font-size: 2rem; margin: 0 0 8px; letter-spacing: -0.02em; }
h2 { font-size: 1.3rem; margin: 48px 0 12px; padding-top: 16px;
     border-top: 1px solid var(--linea); }
h3 { font-size: 1rem; margin: 28px 0 8px; color: var(--tenue); text-transform: uppercase;
     letter-spacing: 0.06em; font-weight: 600; }
p { margin: 0 0 14px; }
.sub { color: var(--tenue); font-size: 0.95rem; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
        gap: 12px; margin: 28px 0; }
.kpi { background: var(--tarjeta); border: 1px solid var(--linea);
       border-radius: 10px; padding: 16px; }
.kpi .valor { font-size: 1.6rem; font-weight: 650; letter-spacing: -0.02em; }
.kpi .etq { color: var(--tenue); font-size: 0.82rem; text-transform: uppercase;
            letter-spacing: 0.05em; }
.tabla-scroll { overflow-x: auto; margin: 12px 0 20px; }
table { border-collapse: collapse; width: 100%; font-size: 0.88rem; min-width: 460px; }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--linea); }
th { color: var(--tenue); font-weight: 600; font-size: 0.78rem; text-transform: uppercase;
     letter-spacing: 0.04em; }
td:nth-child(n+3) { font-variant-numeric: tabular-nums; }
.svg-lab { font-size: 12px; fill: var(--texto); }
.svg-val { font-size: 11px; fill: var(--tenue); font-variant-numeric: tabular-nums; }
.svg-eje { stroke: var(--linea); stroke-width: 1; }
.vacio { color: var(--tenue); font-style: italic; }
.nota { background: var(--tarjeta); border-left: 3px solid var(--acento);
        border-radius: 0 8px 8px 0; padding: 14px 16px; margin: 20px 0; font-size: 0.92rem; }
.nota.alerta { border-left-color: var(--alerta); }
.nota strong { display: block; margin-bottom: 4px; }
footer { margin-top: 56px; padding-top: 20px; border-top: 1px solid var(--linea);
         color: var(--tenue); font-size: 0.85rem; }
code { background: var(--tarjeta); padding: 1px 5px; border-radius: 4px; font-size: 0.88em; }
"""


def generar_reporte(con: duckdb.DuckDBPyConnection, destino: Path | None = None) -> Path:
    destino = destino or (DIR_DOCS / "index.html")
    destino.parent.mkdir(parents=True, exist_ok=True)

    total = con.execute(
        """
        SELECT count(*) AS contratos, sum(monto_pen) AS monto,
               count(DISTINCT codigo_entidad) AS entidades,
               count(DISTINCT id_contratista) AS proveedores,
               min(anio_suscripcion) AS desde, max(anio_suscripcion) AS hasta
        FROM fact_contrato WHERE anio_suscripcion IS NOT NULL
        """
    ).fetchone()

    filas_crudas = con.execute("SELECT count(*) FROM fact_modificacion").fetchone()[0]
    monto_inflado = con.execute(
        "SELECT sum(monto_item * tipo_cambio) FROM fact_modificacion"
    ).fetchone()[0]

    serie = con.execute(
        """
        SELECT anio, monto_pen / 1e9 AS monto_mm FROM mart_resumen_anual
        WHERE anio IS NOT NULL ORDER BY anio
        """
    ).fetchall()

    top_riesgo = con.execute(
        """
        SELECT nombre_entidad, departamento, indice_riesgo, contratos, monto_pen,
               n_inhabilitado, n_resuelto
        FROM mart_riesgo_entidad ORDER BY indice_riesgo DESC LIMIT 12
        """
    ).fetchall()

    banderas = con.execute(
        """
        SELECT * FROM (
            SELECT 'Proveedor inhabilitado ese dia' AS b,
                   count(*) FILTER (WHERE proveedor_inhabilitado) AS n
            FROM mart_contrato_riesgo
            UNION ALL
            SELECT 'Contrato resuelto o anulado',
                   count(*) FILTER (WHERE contrato_resuelto)
            FROM mart_contrato_riesgo
            UNION ALL
            SELECT 'Adicionales sobre 30%',
                   count(*) FILTER (WHERE adicional_excesivo)
            FROM mart_contrato_riesgo
            UNION ALL
            SELECT 'Cuatro o mas modificaciones',
                   count(*) FILTER (WHERE muy_modificado)
            FROM mart_contrato_riesgo
            UNION ALL
            SELECT 'Proveedor con penalidades previas',
                   count(*) FILTER (WHERE proveedor_con_antecedentes)
            FROM mart_contrato_riesgo
            UNION ALL
            SELECT 'Publicado 90+ dias despues',
                   count(*) FILTER (WHERE publicacion_tardia)
            FROM mart_contrato_riesgo
            UNION ALL
            SELECT 'Contratista sin RUC identificable',
                   count(*) FILTER (WHERE contratista_no_identificable)
            FROM mart_contrato_riesgo
        )
        ORDER BY n DESC
        """
    ).fetchall()

    inhabilitados = con.execute(
        """
        SELECT fecha_suscripcion, nombre_entidad, nombre_proveedor, monto_pen, objeto
        FROM mart_contrato_riesgo WHERE proveedor_inhabilitado
        ORDER BY monto_pen DESC LIMIT 10
        """
    ).fetchall()

    concentradas = con.execute(
        """
        SELECT nombre_entidad, anio, hhi, proveedores, contratos, pct_mayor_proveedor,
               proveedor_principal
        FROM mart_concentracion
        WHERE nivel_concentracion = 'ALTA' AND contratos >= 15
        ORDER BY hhi DESC LIMIT 10
        """
    ).fetchall()

    deptos = con.execute(
        """
        SELECT departamento, sum(monto_pen) / 1e9 AS monto_mm
        FROM mart_departamento GROUP BY departamento
        ORDER BY monto_mm DESC LIMIT 12
        """
    ).fetchall()

    locales = con.execute(
        """
        SELECT departamento, avg(pct_proveedor_local) AS pct
        FROM mart_departamento WHERE pct_proveedor_local IS NOT NULL
        GROUP BY departamento HAVING sum(contratos_con_ubicacion) >= 50
        ORDER BY pct DESC LIMIT 12
        """
    ).fetchall()

    contratos, monto, entidades, proveedores, desde, hasta = total
    factor = (monto_inflado / monto) if monto else 1.0

    partes: list[str] = []
    # Documento completo, con charset declarado: sin el meta, el navegador
    # interpreta el archivo como latin-1 y nombres como "ZONA REGISTRAL N° VII"
    # salen con mojibake.
    partes.append("<!doctype html>")
    partes.append("<html lang='es'>")
    partes.append("<head>")
    partes.append("<meta charset='utf-8'>")
    partes.append("<meta name='viewport' content='width=device-width, initial-scale=1'>")
    partes.append(f"<title>Compras publicas del Peru {desde}-{hasta}</title>")
    partes.append(
        "<meta name='description' content='Analisis de las compras publicas del Peru "
        "sobre datos abiertos del portal CONOSCE: star schema en DuckDB, tests de "
        "calidad y tablero de riesgo.'>"
    )
    partes.append(f"<style>{_CSS}</style>")
    partes.append("</head>")
    partes.append("<body>")
    partes.append("<div class='envoltura'>")
    partes.append("<h1>Compras publicas del Peru</h1>")
    partes.append(
        f"<p class='sub'>Contratos suscritos entre {desde} y {hasta} y registrados en SEACE. "
        f"Fuente: portal CONOSCE del OECE (ex-OSCE). "
        f"Generado el {date.today().isoformat()}.</p>"
    )

    partes.append("<div class='kpis'>")
    for etq, val in (
        ("Contratos", _fmt_num(contratos)),
        ("Monto adjudicado", _fmt_soles(monto)),
        ("Entidades", _fmt_num(entidades)),
        ("Proveedores", _fmt_num(proveedores)),
    ):
        partes.append(
            f"<div class='kpi'><div class='valor'>{val}</div>"
            f"<div class='etq'>{etq}</div></div>"
        )
    partes.append("</div>")

    partes.append(
        "<div class='nota alerta'><strong>El dato de origen no dice lo que parece</strong>"
        f"El archivo publicado trae {_fmt_num(filas_crudas)} filas, pero solo "
        f"{_fmt_num(contratos)} contratos: el portal emite una fila por cada modificacion "
        "contractual (adicional, reduccion, prorroga) sin ninguna columna que lo indique. "
        f"Sumar los montos sin colapsar ese grano reporta {_fmt_soles(monto_inflado)} en vez de "
        f"{_fmt_soles(monto)}, un factor de {factor:.2f}x. "
        "El test de unicidad de grano del pipeline es lo que lo detecto.</div>"
    )

    partes.append("<h2>Evolucion anual</h2>")
    partes.append(_columnas([(str(int(a)), m) for a, m in serie], sufijo=""))
    partes.append("<p class='sub'>Monto adjudicado por anio, en miles de millones de soles.</p>")
    partes.append(
        "<div class='nota alerta'><strong>La serie se rompe en 2021</strong>"
        "El numero de contratos cae de 150 072 en 2019 a 5 948 en 2021, pero la contratacion "
        "publica no se desplomo: cambio que se publica. Hasta 2020 el portal incluia compras "
        "menores (mediana de S/ 7 547 en 2019, con 121 459 contratos por debajo de 8 UIT); "
        "desde 2021 solo publica contratos derivados de procedimientos de seleccion (mediana "
        "de S/ 338 507, con 248 contratos bajo 8 UIT). Los montos totales son comparables entre "
        "anios; los conteos de contratos no lo son a traves de 2021.</div>"
    )

    partes.append("<h2>Banderas rojas</h2>")
    partes.append(
        "<p>Cada bandera es una condicion verificable sobre datos publicos. Ninguna prueba "
        "una irregularidad por si sola: son criterios para decidir que contrato revisar.</p>"
    )
    partes.append(_barras_horizontales([(b, float(n)) for b, n in banderas], color=COLOR_ALERTA))

    if inhabilitados:
        partes.append("<h3>Contratos firmados con proveedor inhabilitado</h3>")
        partes.append(
            "<p class='sub'>Cruce entre el registro de contratos y el de inhabilitaciones "
            "vigentes, comparando la fecha de suscripcion contra el periodo de la sancion. "
            "El portal publica ambos registros, pero nunca juntos.</p>"
        )
        partes.append(
            _tabla(
                ["Fecha", "Entidad", "Proveedor", "Objeto", "Monto"],
                [
                    [
                        str(f)[:10],
                        (e or "")[:46],
                        (p or "")[:38],
                        o or "",
                        _fmt_soles(m),
                    ]
                    for f, e, p, m, o in inhabilitados
                ],
            )
        )

    partes.append("<h2>Entidades por indice de riesgo</h2>")
    partes.append(
        "<p>El indice combina cinco senales ponderadas y acotadas a 0-100. Se excluyen "
        "entidades con menos de 10 contratos, donde cualquier porcentaje salta al extremo.</p>"
    )
    partes.append(
        _tabla(
            ["Entidad", "Departamento", "Indice", "Contratos", "Monto", "Inhab.", "Resueltos"],
            [
                [
                    (n or "")[:44],
                    d or "",
                    f"{r:.1f}",
                    _fmt_num(c),
                    _fmt_soles(m),
                    _fmt_num(ni),
                    _fmt_num(nr),
                ]
                for n, d, r, c, m, ni, nr in top_riesgo
            ],
        )
    )

    if concentradas:
        partes.append("<h2>Concentracion de proveedores</h2>")
        partes.append(
            "<p>Indice Herfindahl-Hirschman sobre lo adjudicado por cada entidad en un anio. "
            "Sobre 2500 se considera concentracion alta. Se listan solo entidades con 15 o mas "
            "contratos, donde el indice no es un artefacto de tener pocos casos.</p>"
        )
        partes.append(
            _tabla(
                ["Entidad", "Anio", "HHI", "Proveedores", "Contratos", "% del mayor", "Principal"],
                [
                    [
                        (n or "")[:38],
                        int(a),
                        f"{h:,.0f}",
                        _fmt_num(p),
                        _fmt_num(c),
                        f"{pc:.1f}%",
                        (pp or "")[:30],
                    ]
                    for n, a, h, p, c, pc, pp in concentradas
                ],
            )
        )

    partes.append("<h2>Distribucion geografica</h2>")
    partes.append(_barras_horizontales([(d, m) for d, m in deptos], sufijo=" MM"))
    partes.append(
        "<p class='sub'>Monto adjudicado por departamento de la entidad, "
        "en miles de millones de soles.</p>"
    )

    if locales:
        partes.append("<h3>Cuanto se queda en la region</h3>")
        partes.append(
            _barras_horizontales([(d, p) for d, p in locales], sufijo="%", color="#059669")
        )
        partes.append(
            "<p class='sub'>Porcentaje de contratos adjudicados a un proveedor domiciliado en el "
            "mismo departamento que la entidad. Calculado solo sobre proveedores presentes en el "
            "padron del RNP, la unica fuente que publica su ubicacion.</p>"
        )

    partes.append("<h2>Calidad de los datos</h2>")
    partes.append(
        "<p>El pipeline corre reglas declarativas sobre el modelo antes de publicar nada. "
        "Un <strong>error</strong> significa que el modelo esta mal construido y detiene el "
        "proceso; un <strong>aviso</strong> significa que el dato de origen viene sucio, lo "
        "cual es informacion sobre el registro publico y no un fallo del pipeline.</p>"
    )
    resultados = quality.ejecutar(con)
    aprobadas = sum(r.aprobado for r in resultados)
    errores = sum(r.bloqueante for r in resultados)
    partes.append(
        f"<p class='sub'>{aprobadas} de {len(resultados)} reglas aprobadas, "
        f"{errores} errores.</p>"
    )
    avisos = [r for r in resultados if not r.aprobado and not r.bloqueante]
    if avisos:
        partes.append(
            _tabla(
                ["Aviso", "Filas", "Que significa"],
                [
                    [
                        r.check.nombre.replace("origen::", ""),
                        _fmt_num(r.filas_fallidas),
                        r.check.descripcion,
                    ]
                    for r in sorted(avisos, key=lambda x: -x.filas_fallidas)
                ],
            )
        )

    partes.append("<h2>Metodologia y limites</h2>")
    partes.append(
        "<div class='nota'><strong>Que cubre este dataset</strong>"
        "Contratos derivados de procedimientos de seleccion publicados en SEACE. No incluye "
        "ordenes de compra directas bajo 8 UIT, que son la mayoria de operaciones del Estado "
        "aunque una fraccion menor del monto.</div>"
    )
    partes.append(
        "<div class='nota'><strong>Supuestos declarados</strong>"
        "Los montos en dolares y euros se convierten a soles con un tipo de cambio fijo de "
        "referencia: el portal publica la moneda del contrato pero no el tipo de cambio de la "
        "fecha de suscripcion. Las modificaciones se colapsan tomando el mayor valor observado "
        "como estado acumulado, porque el archivo no publica ni el orden ni la fecha de cada una. "
        "El objeto contractual se infiere del texto libre de la descripcion.</div>"
    )
    partes.append(
        "<div class='nota'><strong>Que no afirma</strong>"
        "Ninguna bandera prueba una irregularidad. Un contrato firmado con un proveedor "
        "inhabilitado puede responder a una sancion posterior aplicada con efecto retroactivo, "
        "o a un error de registro en cualquiera de los dos padrones. El objetivo es priorizar "
        "que revisar, no concluir.</div>"
    )

    partes.append(
        "<footer>Generado por <code>compras-peru</code>, un pipeline de datos abiertos. "
        "Los tests de calidad que respaldan estas cifras corren en cada build.</footer>"
    )
    partes.append("</div>")
    partes.append("</body>")
    partes.append("</html>")

    destino.write_text("\n".join(partes), encoding="utf-8")
    log.info("reporte escrito en %s (%.0f KB)", destino, destino.stat().st_size / 1024)
    return destino
