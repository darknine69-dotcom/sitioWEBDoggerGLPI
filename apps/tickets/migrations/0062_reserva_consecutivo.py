from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tickets", "0061_secuencia_nativa_sqlserver")]

    operations = [
        migrations.CreateModel(
            name="ReservaConsecutivo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("identidad", models.UUIDField(editable=False, unique=True)),
                ("operacion", models.UUIDField(editable=False, unique=True)),
                ("consecutivo", models.PositiveIntegerField(unique=True)),
                ("consumida", models.BooleanField(default=False)),
            ],
        ),
    ]
