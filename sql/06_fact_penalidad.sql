-- Penalidades aplicadas a contratistas. Grano: una penalidad.
--
-- El join se hace contra el contrato agregado a nivel `codigo_contrato`, no
-- contra `fact_contrato` directamente: alli el grano es contrato-item y un
-- contrato con tres items multiplicaria por tres cada penalidad.
--
-- El enlace es parcial a proposito: el diccionario oficial advierte que hasta
-- 2020 el codigo de contrato se generaba concatenando codigo de entidad,
-- convocatoria e item, asi que los codigos antiguos no son comparables con los
-- actuales. `contrato_enlazado` deja explicito cuando el cruce funciono.

CREATE OR REPLACE TABLE fact_penalidad AS
WITH contrato AS (
    SELECT
        codigo_contrato,
        any_value(codigo_entidad)  AS codigo_entidad,
        any_value(id_contratista)  AS id_contratista,
        sum(monto_pen)             AS monto_pen,
        count(*)                   AS items
    FROM fact_contrato
    WHERE codigo_contrato IS NOT NULL
    GROUP BY codigo_contrato
)
SELECT
    p.codigo_contrato,
    p.ruc_proveedor,
    p.tipo_penalidad,
    p.objeto_contrato,
    p.nombre_entidad                                       AS entidad_declarada,
    p.fecha_penalidad,
    year(p.fecha_penalidad)                                AS anio_penalidad,
    p.motivo_penalidad,
    p.monto_penalidad,
    c.codigo_contrato IS NOT NULL                          AS contrato_enlazado,
    c.codigo_entidad,
    c.id_contratista,
    c.monto_pen                                            AS monto_contrato_pen,
    -- Que porcentaje del contrato se fue en penalidad. Por norma la penalidad
    -- por mora tiene tope de 10% del monto; valores por encima merecen mirada.
    CASE WHEN c.monto_pen > 0 THEN p.monto_penalidad / c.monto_pen END AS ratio_penalidad
FROM stg_penalidades p
LEFT JOIN contrato c ON c.codigo_contrato = p.codigo_contrato;
