from importlib import import_module

from django.db import migrations


def inicializar(apps, schema_editor):
    inspeccionar = import_module("apps.tickets.migrations.0055_secuencia_consecutivo").inspeccionar
    ultimo = inspeccionar(apps, schema_editor)
    Secuencia = apps.get_model("tickets", "SecuenciaConsecutivo")
    Secuencia.objects.using(schema_editor.connection.alias).create(pk=1, ultimo=ultimo)


class Migration(migrations.Migration):
    dependencies = [("tickets", "0055_secuencia_consecutivo")]
    operations = [migrations.RunPython(inicializar, migrations.RunPython.noop)]
