"""Completa la columna omitida por introspección de nombres en MySQL/Windows."""
from django.db import migrations, models


def asegurar_columna(apps, schema_editor):
    modelo = apps.get_model("tickets", "CalificacionTecnico")
    conexion = schema_editor.connection
    if conexion.vendor != "mysql":
        return
    with conexion.cursor() as cursor:
        tablas = {nombre.casefold() for nombre in conexion.introspection.table_names(cursor)}
        if modelo._meta.db_table.casefold() not in tablas:
            raise RuntimeError("No existe la tabla de calificaciones")
        columnas = {col.name.casefold() for col in conexion.introspection.get_table_description(cursor, modelo._meta.db_table)}
    campo = modelo._meta.get_field("ticket")
    if campo.column.casefold() not in columnas:
        schema_editor.add_field(modelo, campo)
    with conexion.cursor() as cursor:
        indices = {nombre.casefold() for nombre in conexion.introspection.get_constraints(cursor, modelo._meta.db_table)}
    nuevo = "uq_calificacion_tecnico_usuario_ticket"
    viejo = "uq_calificacion_tecnico_usuario"
    # Crear primero: MySQL puede necesitar el índice antiguo para la FK.
    if nuevo not in indices:
        schema_editor.add_constraint(modelo, models.UniqueConstraint(fields=("tecnico", "usuario", "ticket"), name=nuevo))
    if viejo in indices:
        schema_editor.remove_constraint(modelo, models.UniqueConstraint(fields=("tecnico", "usuario"), name=viejo))


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("tickets", "0062_reserva_consecutivo")]
    operations = [migrations.RunPython(asegurar_columna, migrations.RunPython.noop)]
