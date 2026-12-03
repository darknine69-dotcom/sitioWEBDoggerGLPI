from django.db import migrations, models


def crear_indice(apps, schema_editor):
    modelo = apps.get_model("tickets", "Ticket")
    tabla = schema_editor.quote_name(modelo._meta.db_table)
    columna = schema_editor.quote_name(modelo._meta.get_field("consecutivo_global").column)
    indice = schema_editor.quote_name("ticket_consecutivo_global_unico")
    vendor = schema_editor.connection.vendor
    if vendor not in ("sqlite", "mysql", "microsoft", "mssql", "postgresql"):
        raise RuntimeError(f"Motor no admitido para índice único: {vendor}")
    filtro = "" if vendor == "mysql" else f" WHERE {columna} IS NOT NULL"
    schema_editor.execute(f"CREATE UNIQUE INDEX {indice} ON {tabla} ({columna}){filtro}")


def quitar_indice(apps, schema_editor):
    tabla = schema_editor.quote_name(apps.get_model("tickets", "Ticket")._meta.db_table)
    indice = schema_editor.quote_name("ticket_consecutivo_global_unico")
    if schema_editor.connection.vendor in ("mysql", "microsoft", "mssql"):
        schema_editor.execute(f"DROP INDEX {indice} ON {tabla}")
    else:
        schema_editor.execute(f"DROP INDEX {indice}")


class Migration(migrations.Migration):
    dependencies = [("tickets", "0059_poblar_consecutivos")]
    operations = [migrations.SeparateDatabaseAndState(
        database_operations=[migrations.RunPython(crear_indice, quitar_indice)],
        state_operations=[migrations.AddConstraint(model_name="ticket", constraint=models.UniqueConstraint(fields=["consecutivo_global"], condition=models.Q(consecutivo_global__isnull=False), name="ticket_consecutivo_global_unico"))],
    )]
