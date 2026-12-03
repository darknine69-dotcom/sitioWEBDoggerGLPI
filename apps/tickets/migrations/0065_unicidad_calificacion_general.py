"""Evita votos generales duplicados sin alterar calificaciones históricas."""
from django.db import migrations
import re


def asegurar_unicidad(apps, schema_editor):
    conexion = schema_editor.connection
    if conexion.vendor not in ("mysql", "sqlite"):
        return
    modelo = apps.get_model("tickets", "CalificacionTecnico")
    q = schema_editor.quote_name
    tabla = q(modelo._meta.db_table)
    tecnico = q(modelo._meta.get_field("tecnico").column)
    usuario = q(modelo._meta.get_field("usuario").column)
    ticket = q(modelo._meta.get_field("ticket").column)
    nombre = "uq_calificacion_general"
    with conexion.cursor() as cursor:
        cursor.execute(f"SELECT 1 FROM {tabla} WHERE {ticket} IS NULL GROUP BY {tecnico}, {usuario} HAVING COUNT(*) > 1 LIMIT 1")
        if cursor.fetchone():
            raise RuntimeError("Hay calificaciones generales duplicadas; resolverlas antes de migrar")
        indices = conexion.introspection.get_constraints(cursor, modelo._meta.db_table)
        if nombre in indices:
            info = indices[nombre]
            esperadas = [modelo._meta.get_field("tecnico").column, modelo._meta.get_field("usuario").column]
            if conexion.vendor == "mysql":
                esperadas.append("calificacion_general_unica")
            if not info.get("unique") or [x.casefold() for x in info.get("columns", [])] != [x.casefold() for x in esperadas]:
                raise RuntimeError("El índice de calificación general existente tiene una definición incompatible")
            if conexion.vendor == "sqlite":
                cursor.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = %s", [nombre])
                declaracion = cursor.fetchone()
                if not declaracion or not re.search(r'WHERE\s+["`\[]?ticket_id["`\]]?\s+IS\s+NULL', declaracion[0], re.I):
                    raise RuntimeError("El índice existente no restringe los votos generales")
            else:
                cursor.execute("SELECT DATA_TYPE, GENERATION_EXPRESSION FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND LOWER(TABLE_NAME)=LOWER(%s) AND COLUMN_NAME=%s", [modelo._meta.db_table, "calificacion_general_unica"])
                columna_existente = cursor.fetchone()
                expresion = re.sub(r"[\s`()]+", "", columna_existente[1]).casefold() if columna_existente else ""
                if not columna_existente or columna_existente[0].casefold() != "tinyint" or expresion not in ("casewhenticket_idisnullthen1elsenullend", "casewhenisnullticket_idthen1elsenullend"):
                    raise RuntimeError("La columna generada de calificación general es incompatible")
            return
        if conexion.vendor == "sqlite":
            cursor.execute(f"CREATE UNIQUE INDEX {q(nombre)} ON {tabla} ({tecnico}, {usuario}) WHERE {ticket} IS NULL")
        else:
            columna = "calificacion_general_unica"
            columnas = {c.name.casefold() for c in conexion.introspection.get_table_description(cursor, modelo._meta.db_table)}
            if columna not in columnas:
                cursor.execute(f"ALTER TABLE {tabla} ADD COLUMN {q(columna)} tinyint GENERATED ALWAYS AS (CASE WHEN {ticket} IS NULL THEN 1 ELSE NULL END) STORED")
            cursor.execute("SELECT DATA_TYPE, GENERATION_EXPRESSION FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND LOWER(TABLE_NAME)=LOWER(%s) AND COLUMN_NAME=%s", [modelo._meta.db_table, columna])
            detalle = cursor.fetchone()
            expresion = re.sub(r"[\s`()]+", "", detalle[1]).casefold() if detalle else ""
            if not detalle or detalle[0].casefold() != "tinyint" or expresion not in ("casewhenticket_idisnullthen1elsenullend", "casewhenisnullticket_idthen1elsenullend"):
                raise RuntimeError("La columna generada de calificación general es incompatible")
            cursor.execute(f"CREATE UNIQUE INDEX {q(nombre)} ON {tabla} ({tecnico}, {usuario}, {q(columna)})")


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("tickets", "0064_unicidad_milista_mysql")]
    operations = [migrations.RunPython(asegurar_unicidad, migrations.RunPython.noop)]
