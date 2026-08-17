-- Tabla de hechos principal. Grano: un item de un contrato. Una sola fila.
--
-- Colapsa las multiples filas de modificacion que publica el portal (ver
-- 04_fact_modificacion.sql). Sin este paso, cualquier suma de montos queda
-- inflada 2.6 veces.
--
-- Criterio de agregacion:
--   * `monto_item` se toma con max() porque es constante dentro del grupo
--     (verificado: 0 de 7 591 grupos de 2024 muestran variacion).
--   * adicional, reduccion y prorroga se toman con max() interpretando el mayor
--     valor observado como el estado acumulado final. El archivo no publica el
--     orden ni la fecha de las modificaciones, asi que sumarlas asumiria que son
--     incrementales, cosa que el dato no respalda. max() es la lectura
--     conservadora y queda declarada aqui.

CREATE OR REPLACE TABLE fact_contrato AS
WITH agregado AS (
    SELECT
        codigo_contrato,
        numero_item,
        any_value(codigo_convocatoria)      AS codigo_convocatoria,
        any_value(numero_contrato)          AS numero_contrato,
        any_value(codigo_entidad)           AS codigo_entidad,
        any_value(id_contratista)           AS id_contratista,
        min(anio_archivo)                   AS anio_archivo,

        any_value(fecha_suscripcion)        AS fecha_suscripcion,
        any_value(fecha_publicacion)        AS fecha_publicacion,
        any_value(fecha_inicio)             AS fecha_inicio,
        any_value(fecha_fin)                AS fecha_fin,
        any_value(fecha_fin_actualizada)    AS fecha_fin_actualizada,

        any_value(moneda)                   AS moneda,
        any_value(tipo_cambio)              AS tipo_cambio,
        max(monto_item)                     AS monto_item,
        max(monto_total)                    AS monto_total,
        max(monto_adicional)                AS monto_adicional,
        max(monto_reduccion)                AS monto_reduccion,
        max(monto_prorroga)                 AS monto_prorroga,

        any_value(objeto)                   AS objeto,
        any_value(descripcion)              AS descripcion,
        any_value(duracion_dias)            AS duracion_dias,
        any_value(dias_para_publicar)       AS dias_para_publicar,
        bool_or(tiene_resolucion)           AS tiene_resolucion,
        bool_or(tiene_ruc)                  AS tiene_ruc,
        bool_or(ruc_valido)                 AS ruc_valido,

        -- Cuantas veces se modifico el contrato. Es una senal por si sola: un
        -- contrato con seis modificaciones no se ejecuto como se licito.
        count(*)                            AS modificaciones
    FROM stg_contratos
    WHERE codigo_contrato IS NOT NULL
    GROUP BY codigo_contrato, numero_item
)
SELECT
    a.*,
    CAST(strftime(a.fecha_suscripcion, '%Y%m%d') AS INTEGER) AS id_fecha_suscripcion,
    year(a.fecha_suscripcion)                                AS anio_suscripcion,
    quarter(a.fecha_suscripcion)                             AS trimestre_suscripcion,
    strftime(a.fecha_suscripcion, '%Y-%m')                   AS anio_mes_suscripcion,

    a.monto_item * a.tipo_cambio                             AS monto_pen,
    (a.monto_item + a.monto_adicional - a.monto_reduccion)
        * a.tipo_cambio                                      AS monto_vigente_pen,
    a.monto_adicional * a.tipo_cambio                        AS monto_adicional_pen,
    CASE WHEN a.monto_item > 0
         THEN a.monto_adicional / a.monto_item END           AS ratio_adicional,
    CASE WHEN a.monto_item > 0
         THEN a.monto_prorroga / a.monto_item END            AS ratio_prorroga,

    a.modificaciones > 1                                     AS fue_modificado,
    a.monto_item <= 0                                        AS monto_no_positivo,
    a.fecha_suscripcion IS NULL                              AS sin_fecha_suscripcion,
    a.fecha_fin_actualizada < a.fecha_inicio                 AS vigencia_invertida
FROM agregado a;
