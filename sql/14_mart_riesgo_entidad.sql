-- Indice de riesgo por entidad: el ranking que abre el tablero.
--
-- Combina cinco senales en un puntaje 0-100. La ponderacion es una decision de
-- diseno, no un resultado estadistico, y esta expuesta aqui para que quien lea
-- el tablero pueda discutirla en vez de tener que confiar en ella.
--
-- Se excluyen entidades con menos de 10 contratos: con pocos casos cualquier
-- porcentaje salta al extremo y el ranking se llena de entidades chicas que
-- hicieron dos compras.

CREATE OR REPLACE TABLE mart_riesgo_entidad AS
WITH base AS (
    SELECT
        r.codigo_entidad,
        e.nombre_entidad,
        e.departamento,
        e.nivel_gobierno,
        count(*)                                                   AS contratos,
        sum(r.monto_pen)                                           AS monto_pen,
        count(DISTINCT r.id_contratista)                           AS proveedores,
        avg(r.puntaje_riesgo)                                      AS puntaje_medio_contrato,
        100.0 * count(*) FILTER (WHERE r.proveedor_inhabilitado)       / count(*) AS pct_inhabilitado,
        100.0 * count(*) FILTER (WHERE r.contrato_resuelto)            / count(*) AS pct_resuelto,
        100.0 * count(*) FILTER (WHERE r.adicional_excesivo)           / count(*) AS pct_adicional_excesivo,
        100.0 * count(*) FILTER (WHERE r.publicacion_tardia)           / count(*) AS pct_publicacion_tardia,
        100.0 * count(*) FILTER (WHERE r.contratista_no_identificable) / count(*) AS pct_sin_ruc,
        count(*) FILTER (WHERE r.proveedor_inhabilitado)           AS n_inhabilitado,
        count(*) FILTER (WHERE r.contrato_resuelto)                AS n_resuelto,
        count(*) FILTER (WHERE r.adicional_excesivo)               AS n_adicional_excesivo,
        median(r.dias_para_publicar)                               AS dias_medianos_para_publicar
    FROM mart_contrato_riesgo r
    JOIN dim_entidad e ON e.codigo_entidad = r.codigo_entidad
    GROUP BY r.codigo_entidad, e.nombre_entidad, e.departamento, e.nivel_gobierno
    HAVING count(*) >= 10
),
con_hhi AS (
    SELECT
        b.*,
        -- HHI del ultimo anio con datos de la entidad.
        (SELECT arg_max(c.hhi, c.anio)
         FROM mart_concentracion c
         WHERE c.codigo_entidad = b.codigo_entidad AND c.contratos >= 5) AS hhi_reciente
    FROM base b
)
SELECT
    *,
    -- Cada componente se acota a su tope para que una sola senal extrema no
    -- domine el indice completo.
    round(
        least(pct_inhabilitado       * 4.0, 30)    -- hasta 30 pts
      + least(pct_resuelto           * 3.0, 20)    -- hasta 20 pts
      + least(pct_adicional_excesivo * 0.6, 20)    -- hasta 20 pts
      + least(pct_publicacion_tardia * 0.3, 15)    -- hasta 15 pts
      + least(COALESCE(hhi_reciente, 0) / 10000.0 * 15, 15)  -- hasta 15 pts
    , 1)                                                        AS indice_riesgo
FROM con_hhi
ORDER BY indice_riesgo DESC, monto_pen DESC;
