-- Perfil de cada contratista: cuanto gano, de quien, y su historial.
--
-- `entidades` frente a `contratos` es la lectura interesante: un proveedor con
-- 40 contratos de una sola entidad tiene un perfil distinto al de uno con 40
-- contratos repartidos en 30 entidades, aunque facturen lo mismo.

CREATE OR REPLACE TABLE mart_proveedor AS
WITH actividad AS (
    SELECT
        id_contratista,
        count(*)                                   AS contratos,
        count(DISTINCT codigo_entidad)             AS entidades,
        count(DISTINCT anio_suscripcion)           AS anios_activo,
        sum(monto_pen)                             AS monto_pen,
        median(monto_pen)                          AS monto_mediano_pen,
        min(fecha_suscripcion)                     AS primer_contrato,
        max(fecha_suscripcion)                     AS ultimo_contrato,
        sum(monto_adicional_pen)                   AS monto_adicional_pen,
        count(*) FILTER (WHERE tiene_resolucion)   AS contratos_resueltos,
        arg_max(codigo_entidad, monto_pen)         AS entidad_principal,
        max(monto_pen)                             AS mayor_contrato_pen
    FROM fact_contrato
    WHERE fecha_suscripcion IS NOT NULL
    GROUP BY id_contratista
),
concentracion_cliente AS (
    -- Que porcentaje de lo que factura el proveedor viene de un solo cliente.
    SELECT
        id_contratista,
        max(monto_entidad) / nullif(sum(monto_entidad), 0) * 100 AS pct_entidad_principal
    FROM (
        SELECT id_contratista, codigo_entidad, sum(monto_pen) AS monto_entidad
        FROM fact_contrato
        GROUP BY id_contratista, codigo_entidad
    )
    GROUP BY id_contratista
),
penalidades AS (
    SELECT ruc_proveedor, count(*) AS penalidades, sum(monto_penalidad) AS monto_penalidad
    FROM fact_penalidad
    GROUP BY ruc_proveedor
)
SELECT
    a.id_contratista,
    d.nombre_proveedor,
    d.ruc_proveedor,
    d.pais_origen,
    d.departamento_proveedor,
    d.es_extranjero,
    d.en_padron,
    a.contratos,
    a.entidades,
    a.anios_activo,
    a.monto_pen,
    a.monto_mediano_pen,
    a.mayor_contrato_pen,
    a.monto_adicional_pen,
    a.contratos_resueltos,
    a.primer_contrato,
    a.ultimo_contrato,
    cc.pct_entidad_principal,
    e.nombre_entidad                               AS nombre_entidad_principal,
    e.departamento                                 AS departamento_entidad_principal,
    COALESCE(pe.penalidades, 0)                    AS penalidades,
    COALESCE(pe.monto_penalidad, 0)                AS monto_penalidad,
    d.sanciones_historicas,
    d.tiene_sancion_abierta,
    -- Proveedor cuya facturacion depende casi entera de un solo cliente
    -- publico y ademas acumula sanciones o resoluciones.
    (cc.pct_entidad_principal >= 80 AND a.contratos >= 5)                  AS dependiente_de_un_cliente,
    (d.sanciones_historicas > 0 OR a.contratos_resueltos > 0
     OR COALESCE(pe.penalidades, 0) > 0)                                   AS con_antecedentes
FROM actividad a
JOIN dim_proveedor          d  ON d.id_contratista = a.id_contratista
LEFT JOIN concentracion_cliente cc ON cc.id_contratista = a.id_contratista
LEFT JOIN dim_entidad       e  ON e.codigo_entidad = a.entidad_principal
LEFT JOIN penalidades       pe ON pe.ruc_proveedor = d.ruc_proveedor;
