-- Corte geografico: como se reparte y como se comporta el gasto por region.
--
-- `pct_proveedor_local` responde una pregunta con sustancia economica: cuanto
-- del dinero que gasta una region se queda en proveedores de esa region. Cruza
-- la ubicacion de la entidad con la del proveedor en el padron del RNP.

CREATE OR REPLACE TABLE mart_departamento AS
WITH contratos_ubicados AS (
    SELECT
        e.departamento                                   AS departamento_entidad,
        p.departamento_proveedor,
        c.anio_suscripcion                               AS anio,
        c.monto_pen,
        c.objeto,
        r.puntaje_riesgo,
        r.proveedor_inhabilitado,
        p.en_padron
    FROM fact_contrato c
    JOIN dim_entidad   e ON e.codigo_entidad  = c.codigo_entidad
    JOIN dim_proveedor p ON p.id_contratista  = c.id_contratista
    LEFT JOIN mart_contrato_riesgo r
           ON r.codigo_contrato = c.codigo_contrato AND r.numero_item = c.numero_item
    WHERE c.anio_suscripcion IS NOT NULL
)
SELECT
    departamento_entidad                                 AS departamento,
    anio,
    count(*)                                             AS contratos,
    sum(monto_pen)                                       AS monto_pen,
    median(monto_pen)                                    AS monto_mediano_pen,
    avg(puntaje_riesgo)                                  AS puntaje_medio_riesgo,
    count(*) FILTER (WHERE proveedor_inhabilitado)       AS contratos_con_inhabilitado,
    -- Solo se computa sobre proveedores presentes en el padron: de los demas no
    -- se conoce la ubicacion y contarlos como "no locales" seria inventar.
    100.0 * count(*) FILTER (WHERE en_padron AND departamento_proveedor = departamento_entidad)
          / nullif(count(*) FILTER (WHERE en_padron), 0) AS pct_proveedor_local,
    count(*) FILTER (WHERE en_padron)                    AS contratos_con_ubicacion,
    sum(monto_pen) FILTER (WHERE objeto = 'OBRA')        AS monto_obras_pen,
    sum(monto_pen) FILTER (WHERE objeto = 'SERVICIO')    AS monto_servicios_pen,
    sum(monto_pen) FILTER (WHERE objeto = 'BIEN')        AS monto_bienes_pen
FROM contratos_ubicados
GROUP BY departamento_entidad, anio
ORDER BY departamento, anio;
