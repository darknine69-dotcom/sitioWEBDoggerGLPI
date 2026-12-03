import re

from django.db import migrations, models


def inspeccionar(apps, schema_editor):
    Ticket = apps.get_model("tickets", "Ticket")
    usados = {}
    total = 0
    for pk, codigo in Ticket._base_manager.using(schema_editor.connection.alias).values_list("pk", "codigo").iterator():
        total += 1
        match = re.fullmatch(r"(?:HD|DG-[A-Z]{2})-(\d+)", codigo or "", re.IGNORECASE)
        if match:
            numero = int(match.group(1))
            if numero in usados:
                raise RuntimeError(f"Consecutivo histórico duplicado {numero}; ejecutar diagnosticar_consecutivos y resolver manualmente")
            usados[numero] = pk
    return max(total, max(usados, default=0))


def comprobar(apps, schema_editor):
    inspeccionar(apps, schema_editor)


class Migration(migrations.Migration):
    dependencies = [("tickets", "0054_perfil_cuentas_cobertura")]
    operations = [
        migrations.RunPython(comprobar, migrations.RunPython.noop),
        migrations.CreateModel(name="SecuenciaConsecutivo", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("ultimo", models.PositiveIntegerField(default=0)),
        ]),
    ]
