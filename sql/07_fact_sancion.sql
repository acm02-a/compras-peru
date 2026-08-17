-- Sanciones de inhabilitacion. Grano: una resolucion sancionadora.
--
-- Un mismo proveedor puede acumular varias, incluso solapadas en el tiempo.

CREATE OR REPLACE TABLE fact_sancion AS
SELECT
    s.ruc_proveedor,
    s.nombre_proveedor,
    s.numero_resolucion,
    s.motivo_sancion,
    s.fecha_inicio_sancion,
    s.fecha_fin_sancion,
    s.sancion_abierta,
    year(s.fecha_inicio_sancion)                                       AS anio_sancion,
    date_diff('day', s.fecha_inicio_sancion, s.fecha_fin_sancion)      AS dias_inhabilitacion,
    -- Una sancion sin fecha de fin se representa con 2099-12-31; medir su
    -- duracion no tiene sentido, por eso se separa de las acotadas.
    NOT s.sancion_abierta                                              AS duracion_confiable
FROM stg_sancionados s;
