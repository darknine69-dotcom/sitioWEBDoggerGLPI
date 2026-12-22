"""Diagnostico de FCM para ejecutar desde cPanel; no envia ni modifica datos."""
import os
import sys
from pathlib import Path

# En cPanel, ajustar esta ruta a la raiz real de la aplicacion.
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.core.management import call_command

for comando in ("check", "comprobar_firebase", "estado_dispositivos_fcm"):
    print("\n---", comando, "---", flush=True)
    call_command(comando)
