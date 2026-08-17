-- Dimension de tiempo a nivel dia.
--
-- Se genera por rango en vez de derivarla de las fechas observadas para que los
-- meses sin contratos aparezcan igual en las series (un mes sin filas no es un
-- mes ausente, es un cero).

CREATE OR REPLACE TABLE dim_tiempo AS
WITH rango AS (
    SELECT
        least(
            (SELECT min(fecha_suscripcion) FROM stg_contratos),
            (SELECT min(fecha_penalidad)   FROM stg_penalidades)
        ) AS desde,
        greatest(
            (SELECT max(fecha_suscripcion) FROM stg_contratos),
            (SELECT max(fecha_penalidad)   FROM stg_penalidades)
        ) AS hasta
),
dias AS (
    SELECT unnest(generate_series(
        date_trunc('year', (SELECT desde FROM rango)),
        date_trunc('year', (SELECT hasta FROM rango)) + INTERVAL 1 YEAR - INTERVAL 1 DAY,
        INTERVAL 1 DAY
    ))::DATE AS fecha
)
SELECT
    fecha,
    CAST(strftime(fecha, '%Y%m%d') AS INTEGER)      AS id_fecha,
    year(fecha)                                     AS anio,
    quarter(fecha)                                  AS trimestre,
    month(fecha)                                    AS mes,
    strftime(fecha, '%Y-%m')                        AS anio_mes,
    CASE month(fecha)
        WHEN  1 THEN 'ENE' WHEN  2 THEN 'FEB' WHEN  3 THEN 'MAR' WHEN  4 THEN 'ABR'
        WHEN  5 THEN 'MAY' WHEN  6 THEN 'JUN' WHEN  7 THEN 'JUL' WHEN  8 THEN 'AGO'
        WHEN  9 THEN 'SET' WHEN 10 THEN 'OCT' WHEN 11 THEN 'NOV' ELSE 'DIC'
    END                                             AS nombre_mes,
    dayofweek(fecha) IN (0, 6)                      AS es_fin_de_semana,
    -- El ultimo trimestre concentra el gasto publico peruano por el cierre
    -- presupuestal; marcarlo permite medir ese sesgo estacional.
    quarter(fecha) = 4                              AS es_cierre_presupuestal
FROM dias
ORDER BY fecha;
