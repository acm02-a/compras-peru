-- Concentracion de proveedores por entidad y anio, medida con el indice
-- Herfindahl-Hirschman (HHI).
--
-- El HHI suma el cuadrado de la participacion porcentual de cada proveedor en
-- lo adjudicado por la entidad. Va de ~0 (muchos proveedores parejos) a 10 000
-- (un solo proveedor se lleva todo). La referencia usada por autoridades de
-- competencia es: bajo 1500, moderado 1500-2500, alto sobre 2500.
--
-- Un HHI alto NO prueba irregularidad: una entidad chica que hace tres
-- contratos al anio da 3333 por aritmetica, no por captura. Por eso se exige un
-- minimo de contratos para calificar y se reporta el conteo al lado del indice.

CREATE OR REPLACE TABLE mart_concentracion AS
WITH por_proveedor AS (
    SELECT
        codigo_entidad,
        anio_suscripcion                       AS anio,
        id_contratista,
        sum(monto_pen)                         AS monto_proveedor,
        count(*)                               AS contratos_proveedor
    FROM fact_contrato
    WHERE anio_suscripcion IS NOT NULL
      AND monto_pen > 0
    GROUP BY codigo_entidad, anio_suscripcion, id_contratista
),
participacion AS (
    SELECT
        *,
        sum(monto_proveedor) OVER (PARTITION BY codigo_entidad, anio) AS monto_entidad,
        100.0 * monto_proveedor
            / sum(monto_proveedor) OVER (PARTITION BY codigo_entidad, anio) AS pct
    FROM por_proveedor
),
indice AS (
    SELECT
        codigo_entidad,
        anio,
        sum(pct * pct)                         AS hhi,
        count(*)                               AS proveedores,
        sum(contratos_proveedor)               AS contratos,
        max(monto_entidad)                     AS monto_pen,
        max(pct)                               AS pct_mayor_proveedor,
        arg_max(id_contratista, monto_proveedor) AS id_proveedor_principal
    FROM participacion
    GROUP BY codigo_entidad, anio
)
SELECT
    i.*,
    e.nombre_entidad,
    e.departamento,
    e.nivel_gobierno,
    p.nombre_proveedor                         AS proveedor_principal,
    CASE
        WHEN i.contratos < 5   THEN 'NO EVALUABLE'
        WHEN i.hhi >= 2500     THEN 'ALTA'
        WHEN i.hhi >= 1500     THEN 'MODERADA'
        ELSE 'BAJA'
    END                                        AS nivel_concentracion
FROM indice i
JOIN dim_entidad     e ON e.codigo_entidad = i.codigo_entidad
LEFT JOIN dim_proveedor p ON p.id_contratista = i.id_proveedor_principal;
