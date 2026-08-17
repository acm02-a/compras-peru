-- Banderas rojas a nivel de contrato.
--
-- Cada bandera es una condicion verificable sobre datos publicos. Ninguna
-- prueba una irregularidad por si sola: son criterios de priorizacion para
-- decidir que contrato vale la pena revisar a mano, que es exactamente para lo
-- que sirve un tablero de control interno.

CREATE OR REPLACE TABLE mart_contrato_riesgo AS
WITH banderas AS (
    SELECT
        c.codigo_contrato,
        c.numero_item,
        c.codigo_entidad,
        c.id_contratista,
        c.anio_suscripcion,
        c.fecha_suscripcion,
        c.objeto,
        c.descripcion,
        c.monto_pen,
        c.monto_adicional_pen,
        c.ratio_adicional,
        c.dias_para_publicar,
        c.tiene_resolucion,
        c.modificaciones,

        -- 1. Adjudicado a un proveedor que estaba inhabilitado ese dia.
        --    Es el cruce mas fuerte del modelo: une dos registros publicos que
        --    el portal nunca presenta juntos.
        EXISTS (
            SELECT 1
            FROM fact_sancion s
            WHERE s.ruc_proveedor = c.id_contratista
              AND c.fecha_suscripcion BETWEEN s.fecha_inicio_sancion AND s.fecha_fin_sancion
        )                                                     AS proveedor_inhabilitado,

        -- 2. El contrato crecio mas de 30% via adicionales. La norma permite
        --    hasta 25% (15% en obras, ampliable); pasar de 30% sugiere que lo
        --    licitado no era lo que realmente se iba a ejecutar.
        COALESCE(c.ratio_adicional, 0) > 0.30                 AS adicional_excesivo,

        -- 2b. El contrato acumula cuatro o mas modificaciones registradas.
        c.modificaciones >= 4                                 AS muy_modificado,

        -- 3. El contrato fue resuelto o anulado.
        c.tiene_resolucion                                    AS contrato_resuelto,

        -- 4. Se publico mas de 90 dias despues de firmarse. La norma exige
        --    publicar en SEACE dentro de los plazos del reglamento; tres meses
        --    de demora es opacidad, no tramite.
        c.dias_para_publicar > 90                             AS publicacion_tardia,

        -- 5. El contratista no tiene RUC de 11 digitos identificable.
        NOT c.tiene_ruc                                       AS contratista_no_identificable,

        -- 6. El proveedor acumula penalidades en otros contratos.
        EXISTS (
            SELECT 1
            FROM fact_penalidad p
            WHERE p.ruc_proveedor = c.id_contratista
              AND p.fecha_penalidad < c.fecha_suscripcion
        )                                                     AS proveedor_con_antecedentes
    FROM fact_contrato c
    WHERE c.fecha_suscripcion IS NOT NULL
)
SELECT
    b.*,
    e.nombre_entidad,
    e.departamento,
    e.nivel_gobierno,
    p.nombre_proveedor,
    p.es_extranjero,
    -- Puntaje ponderado: las banderas no pesan igual. Contratar a un
    -- inhabilitado es una infraccion; publicar tarde es una mala practica.
    (CASE WHEN b.proveedor_inhabilitado       THEN 35 ELSE 0 END
   + CASE WHEN b.contrato_resuelto            THEN 25 ELSE 0 END
   + CASE WHEN b.adicional_excesivo           THEN 15 ELSE 0 END
   + CASE WHEN b.proveedor_con_antecedentes   THEN 10 ELSE 0 END
   + CASE WHEN b.muy_modificado               THEN  5 ELSE 0 END
   + CASE WHEN b.publicacion_tardia           THEN  5 ELSE 0 END
   + CASE WHEN b.contratista_no_identificable THEN  5 ELSE 0 END) AS puntaje_riesgo,
    (b.proveedor_inhabilitado::INT + b.adicional_excesivo::INT + b.contrato_resuelto::INT
   + b.publicacion_tardia::INT + b.contratista_no_identificable::INT
   + b.proveedor_con_antecedentes::INT + b.muy_modificado::INT)   AS banderas_activas
FROM banderas b
JOIN dim_entidad        e ON e.codigo_entidad = b.codigo_entidad
LEFT JOIN dim_proveedor p ON p.id_contratista = b.id_contratista;
