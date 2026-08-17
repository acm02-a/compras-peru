-- Dimension de entidades contratantes.
--
-- Se parte de las entidades que aparecen en los contratos, no del catalogo: el
-- catalogo tiene entidades que nunca contrataron, y hay contratos de entidades
-- que el catalogo no lista. La bandera `en_catalogo` deja visible ese hueco en
-- vez de esconderlo con un INNER JOIN.

CREATE OR REPLACE TABLE dim_entidad AS
WITH entidades_observadas AS (
    SELECT DISTINCT codigo_entidad
    FROM stg_contratos
    WHERE codigo_entidad IS NOT NULL
)
SELECT
    o.codigo_entidad,
    COALESCE(e.nombre_entidad, 'ENTIDAD SIN CATALOGAR ' || o.codigo_entidad) AS nombre_entidad,
    COALESCE(e.departamento,   'NO DETERMINADO')                            AS departamento,
    COALESCE(e.provincia,      'NO DETERMINADO')                            AS provincia,
    COALESCE(e.distrito,       'NO DETERMINADO')                            AS distrito,
    COALESCE(e.nivel_gobierno, 'NO DETERMINADO')                            AS nivel_gobierno,
    e.ruc_entidad,
    e.estado,
    e.codigo_entidad IS NOT NULL                                            AS en_catalogo
FROM entidades_observadas o
LEFT JOIN stg_entidades e USING (codigo_entidad);
