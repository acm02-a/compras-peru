-- Resumen ejecutivo por anio: el numero grande de cada tarjeta del tablero.
--
-- Se filtra por `anio_suscripcion` y no por el anio del archivo: un contrato
-- suscrito en diciembre suele publicarse (y archivarse) al anio siguiente, asi
-- que agrupar por archivo desplazaria toda la serie.
--
-- ATENCION AL COMPARAR ANIOS: la cobertura del dataset cambia en 2021. Hasta
-- 2020 el portal publicaba tambien compras menores (mediana de S/ 7 500 en 2019,
-- 121 459 contratos bajo 8 UIT); desde 2021 solo publica contratos derivados de
-- procedimientos de seleccion (mediana de S/ 338 000, 248 contratos bajo 8 UIT).
-- La caida de 150 072 a 5 948 contratos entre 2019 y 2021 es un cambio de
-- criterio de publicacion, no un colapso de la contratacion publica. La columna
-- `regimen_cobertura` deja la ruptura visible en el propio dato.

CREATE OR REPLACE TABLE mart_resumen_anual AS
SELECT
    anio_suscripcion                                       AS anio,
    count(*)                                               AS contratos,
    count(DISTINCT codigo_entidad)                         AS entidades,
    count(DISTINCT id_contratista)                         AS proveedores,
    sum(monto_pen)                                         AS monto_pen,
    median(monto_pen)                                      AS monto_mediano_pen,
    CASE WHEN anio_suscripcion <= 2020
         THEN 'AMPLIA (incluye compras menores)'
         ELSE 'PROCEDIMIENTOS DE SELECCION' END            AS regimen_cobertura,
    -- 8 UIT es el umbral bajo el cual una compra no requiere procedimiento de
    -- seleccion. Su peso por anio es lo que evidencia el cambio de cobertura.
    count(*) FILTER (WHERE monto_pen < 8 * 5350)           AS contratos_bajo_8uit,
    sum(monto_adicional_pen)                               AS monto_adicional_pen,
    sum(monto_adicional_pen) / nullif(sum(monto_pen), 0)   AS pct_adicional,
    count(*) FILTER (WHERE tiene_resolucion)               AS contratos_resueltos,
    count(*) FILTER (WHERE fue_modificado)                 AS contratos_modificados,
    sum(modificaciones)                                    AS filas_publicadas,
    count(*) FILTER (WHERE NOT tiene_ruc)                  AS contratos_sin_ruc,
    median(dias_para_publicar)                             AS dias_medianos_para_publicar,
    count(*) FILTER (WHERE trimestre_suscripcion = 4)      AS contratos_cierre_anio,
    sum(monto_pen) FILTER (WHERE trimestre_suscripcion = 4)
        / nullif(sum(monto_pen), 0)                        AS pct_monto_cierre_anio,
    -- Conteos de banderas por anio. Van aqui, y no se derivan de
    -- `mart_contrato_riesgo`, porque ese mart se exporta truncado a las 20 000
    -- filas de mayor riesgo: contar sobre el se toparia con el limite del
    -- export en vez de reflejar el dataset. Un contrato pertenece a un solo
    -- anio, asi que estos conteos si son sumables entre anios.
    (SELECT count(*) FROM mart_contrato_riesgo r
     WHERE r.anio_suscripcion = f.anio_suscripcion
       AND r.banderas_activas > 0)                         AS contratos_con_bandera,
    (SELECT count(*) FROM mart_contrato_riesgo r
     WHERE r.anio_suscripcion = f.anio_suscripcion
       AND r.proveedor_inhabilitado)                       AS contratos_inhabilitado,
    (SELECT count(*) FROM mart_contrato_riesgo r
     WHERE r.anio_suscripcion = f.anio_suscripcion
       AND r.publicacion_tardia)                           AS contratos_publicacion_tardia,
    (SELECT count(*) FROM mart_contrato_riesgo r
     WHERE r.anio_suscripcion = f.anio_suscripcion
       AND r.adicional_excesivo)                           AS contratos_adicional_excesivo
FROM fact_contrato f
WHERE anio_suscripcion IS NOT NULL
GROUP BY anio_suscripcion
ORDER BY anio;
