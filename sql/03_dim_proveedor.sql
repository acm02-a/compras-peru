-- Dimension de proveedores (contratistas).
--
-- La llave es `id_contratista`, el identificador tal como lo publica el portal,
-- porque entre 35% y 40% de los contratos traen un identificador que no es un
-- RUC de 11 digitos. Usar el RUC como llave perderia esos contratos.
--
-- El nombre viene del padron del RNP, que es la unica fuente que lo tiene: el
-- archivo de contratos jamas publica la razon social del adjudicatario.

CREATE OR REPLACE TABLE dim_proveedor AS
WITH contratistas AS (
    SELECT
        id_contratista,
        any_value(ruc_contratista)          AS ruc_proveedor,
        bool_or(tiene_ruc)                  AS tiene_ruc,
        bool_or(ruc_valido)                 AS ruc_valido,
        bool_or(contratista_extranjero)     AS marcado_extranjero
    FROM stg_contratos
    WHERE id_contratista IS NOT NULL
    GROUP BY id_contratista
),
sanciones AS (
    SELECT
        ruc_proveedor,
        count(*)                            AS sanciones_historicas,
        max(fecha_fin_sancion)              AS fin_ultima_sancion,
        bool_or(sancion_abierta)            AS tiene_sancion_abierta
    FROM stg_sancionados
    GROUP BY ruc_proveedor
)
SELECT
    c.id_contratista,
    c.ruc_proveedor,
    c.tiene_ruc,
    c.ruc_valido,
    -- Se prefiere el padron; si el proveedor no esta en el padron, el registro
    -- de sancionados a veces si trae la razon social.
    COALESCE(p.nombre_proveedor, s_nom.nombre_proveedor,
             'CONTRATISTA ' || c.id_contratista)         AS nombre_proveedor,
    COALESCE(p.pais_origen, 'NO DETERMINADO')            AS pais_origen,
    COALESCE(p.departamento_proveedor, 'NO DETERMINADO') AS departamento_proveedor,
    COALESCE(p.tipo_registro, 'NO DETERMINADO')          AS tipo_registro,
    c.marcado_extranjero
        OR (p.pais_origen IS NOT NULL AND p.pais_origen <> 'PERU')          AS es_extranjero,
    p.ruc_proveedor IS NOT NULL                          AS en_padron,
    COALESCE(sa.sanciones_historicas, 0)                 AS sanciones_historicas,
    COALESCE(sa.tiene_sancion_abierta, FALSE)            AS tiene_sancion_abierta,
    sa.fin_ultima_sancion
FROM contratistas c
LEFT JOIN stg_proveedores p ON p.ruc_proveedor = c.ruc_proveedor
LEFT JOIN sanciones      sa ON sa.ruc_proveedor = c.ruc_proveedor
LEFT JOIN (
    SELECT ruc_proveedor, any_value(nombre_proveedor) AS nombre_proveedor
    FROM stg_sancionados
    GROUP BY ruc_proveedor
) s_nom ON s_nom.ruc_proveedor = c.ruc_proveedor;
