import re
from importlib import import_module
from django.db import migrations


def poblar(apps, schema_editor):
    import_module("apps.tickets.migrations.0055_secuencia_consecutivo").inspeccionar(apps, schema_editor)
    modelo = apps.get_model("tickets", "Ticket")
    alias = schema_editor.connection.alias
    for pk, codigo in modelo._base_manager.using(alias).values_list("pk", "codigo").iterator():
        match = re.fullmatch(r"(?:HD|DG-[A-Z]{2})-(\d+)", codigo or "", re.IGNORECASE)
        if match:
            modelo._base_manager.using(alias).filter(pk=pk).update(consecutivo_global=int(match.group(1)))


class Migration(migrations.Migration):
    dependencies = [("tickets", "0058_campo_consecutivo_global")]
    operations = [migrations.RunPython(poblar, migrations.RunPython.noop)]
