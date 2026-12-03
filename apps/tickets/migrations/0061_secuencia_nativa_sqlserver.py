from django.db import migrations


def crear(apps, schema_editor):
    if schema_editor.connection.vendor not in ("microsoft", "mssql"):
        return
    Secuencia = apps.get_model("tickets", "SecuenciaConsecutivo")
    ultimo = Secuencia.objects.using(schema_editor.connection.alias).values_list("ultimo", flat=True).get(pk=1)
    if ultimo >= 999999:
        raise RuntimeError("Consecutivo histórico agotado; no se crea la secuencia SQL Server")
    schema_editor.execute(f"CREATE SEQUENCE dbo.dogger_ticket_consecutivo AS BIGINT START WITH {int(ultimo) + 1} INCREMENT BY 1 MINVALUE 1 MAXVALUE 999999 NO CYCLE")


def quitar(apps, schema_editor):
    if schema_editor.connection.vendor in ("microsoft", "mssql"):
        schema_editor.execute("DROP SEQUENCE dbo.dogger_ticket_consecutivo")


class Migration(migrations.Migration):
    dependencies = [("tickets", "0060_indice_consecutivo_global")]
    operations = [migrations.RunPython(crear, quitar)]
