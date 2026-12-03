from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tickets", "0057_comprobar_consecutivos")]
    operations = [migrations.AddField(model_name="ticket", name="consecutivo_global", field=models.PositiveIntegerField(null=True, blank=True, editable=False))]
