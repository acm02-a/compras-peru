-- Modificaciones contractuales. Grano: una fila del archivo publicado.
--
-- Este es el hallazgo central del modelado. El archivo de contratos NO trae una
-- fila por contrato: trae una fila por cada modificacion registrada sobre el
-- contrato (adicional, reduccion, prorroga). El contrato 2293071 de 2024, por
-- ejemplo, aparece seis veces con el mismo monto y seis combinaciones distintas
-- de adicional y reduccion.
--
-- No hay ninguna columna que lo indique: ni un numero de modificacion, ni una
-- fecha, ni un tipo. Se descubre solo al comprobar la unicidad del grano, y
-- pasarlo por alto infla el gasto reportado en 163% (factor 2.63x en 2024).
--
-- Como el archivo no publica el orden ni la fecha de cada modificacion, aqui se
-- conserva cada fila tal cual y es `fact_contrato` quien colapsa el grupo.

CREATE OR REPLACE TABLE fact_modificacion AS
SELECT
    c.codigo_contrato,
    c.numero_item,
    c.codigo_entidad,
    c.id_contratista,
    c.anio_archivo,
    c.fecha_suscripcion,
    c.moneda,
    c.tipo_cambio,
    c.monto_item,
    c.monto_adicional,
    c.monto_reduccion,
    c.monto_prorroga,
    -- Numero de fila dentro del grupo. Es un orden arbitrario y estable, no
    -- cronologico: sirve para contar modificaciones, no para fechar ninguna.
    row_number() OVER (
        PARTITION BY c.codigo_contrato, c.numero_item
        ORDER BY c.monto_adicional, c.monto_reduccion, c.monto_prorroga
    )                                                       AS secuencia
FROM stg_contratos c;
