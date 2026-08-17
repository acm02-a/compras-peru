-- Actividad de cada entidad por anio.
--
-- Existe para que el tablero pueda contar entidades unicas en cualquier rango de
-- anios. `mart_resumen_anual` trae el conteo por anio, pero sumarlo entre anios
-- contaria varias veces a la entidad que contrata todos los anios; y
-- `mart_riesgo_entidad` solo incluye a las que superan 10 contratos.
--
-- A diferencia de `mart_contrato_riesgo`, este mart se exporta completo: es
-- chico y los KPI del tablero tienen que salir de una tabla sin truncar.

CREATE OR REPLACE TABLE mart_entidad_anio AS
SELECT
    c.codigo_entidad,
    e.nombre_entidad,
    e.departamento,
    e.nivel_gobierno,
    c.anio_suscripcion                                   AS anio,
    count(*)                                             AS contratos,
    sum(c.monto_pen)                                     AS monto_pen,
    count(DISTINCT c.id_contratista)                     AS proveedores,
    count(*) FILTER (WHERE c.tiene_resolucion)           AS contratos_resueltos
FROM fact_contrato c
JOIN dim_entidad e ON e.codigo_entidad = c.codigo_entidad
WHERE c.anio_suscripcion IS NOT NULL
GROUP BY c.codigo_entidad, e.nombre_entidad, e.departamento, e.nivel_gobierno,
         c.anio_suscripcion;
