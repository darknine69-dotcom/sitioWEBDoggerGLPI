"""Hace efectivas en MySQL las unicidades condicionales de Mi lista."""
from django.db import migrations


def asegurar_unicidad(apps, schema_editor):
    conexion = schema_editor.connection
    if conexion.vendor != "mysql":
        return
    modelo = apps.get_model("tickets", "ElementoMiLista")
    quote = schema_editor.quote_name
    tabla = quote(modelo._meta.db_table)
    observador = quote(modelo._meta.get_field("observador").column)
    usuario = quote(modelo._meta.get_field("usuario").column)
    punto = quote(modelo._meta.get_field("punto").column)
    correo = quote(modelo._meta.get_field("usuario_email").column)
    # Comprobar todas las reglas antes de ejecutar DDL no transaccional.
    with conexion.cursor() as cursor:
        for campo, condicion, etiqueta in ((usuario, f"{usuario} IS NOT NULL", "usuario"),
                                            (punto, f"{punto} IS NOT NULL", "punto"),
                                            (correo, f"{correo} > ''", "correo")):
            cursor.execute(f"SELECT 1 FROM {tabla} WHERE {condicion} GROUP BY {observador}, {campo} HAVING COUNT(*) > 1 LIMIT 1")
            if cursor.fetchone():
                raise RuntimeError(f"Mi lista contiene duplicados por {etiqueta}; resolverlos antes de migrar")
        columnas = {c.name.casefold() for c in conexion.introspection.get_table_description(cursor, modelo._meta.db_table)}
        indices = {n.casefold() for n in conexion.introspection.get_constraints(cursor, modelo._meta.db_table)}
        auxiliar = "milista_correo_unico"
        if auxiliar not in columnas:
            cursor.execute(f"ALTER TABLE {tabla} ADD COLUMN {quote(auxiliar)} varchar(150) GENERATED ALWAYS AS (CASE WHEN {correo} > '' THEN {correo} ELSE NULL END) STORED")
        for nombre, campo in (("uq_milista_obs_usuario", usuario), ("uq_milista_obs_punto", punto), ("uq_milista_obs_email", quote(auxiliar))):
            if nombre not in indices:
                cursor.execute(f"CREATE UNIQUE INDEX {quote(nombre)} ON {tabla} ({observador}, {campo})")


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("tickets", "0063_reparar_columna_calificacion")]
    operations = [migrations.RunPython(asegurar_unicidad, migrations.RunPython.noop)]
