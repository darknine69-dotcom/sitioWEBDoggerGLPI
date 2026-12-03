from importlib import import_module
from django.db import migrations


def comprobar(apps, schema_editor):
    import_module("apps.tickets.migrations.0055_secuencia_consecutivo").inspeccionar(apps, schema_editor)


class Migration(migrations.Migration):
    dependencies = [("tickets", "0056_inicializar_secuencia")]
    operations = [migrations.RunPython(comprobar, migrations.RunPython.noop)]
