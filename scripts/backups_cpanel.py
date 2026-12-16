"""Entrada para cPanel cuando solo se puede ejecutar un archivo Python.

Configura DOGGER_BACKUP_ACTION en el entorno; no pongas claves en este archivo.
"""
import os
import sys
from pathlib import Path

raiz = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(raiz))
os.chdir(raiz)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

import django  # noqa: E402
django.setup()
from django.core.management import call_command  # noqa: E402

accion = os.environ.get('DOGGER_BACKUP_ACTION', 'procesar')
if accion == 'programar':
    call_command('ejecutar_backups_programados')
elif accion == 'procesar':
    call_command('procesar_backups')
elif accion == 'vigilar':
    call_command('vigilar_backups')
elif accion == 'limpiar_simulacion':
    call_command('limpiar_backups')
elif accion == 'crear':
    call_command('crear_backup', tipo=os.environ.get('DOGGER_BACKUP_TYPE', 'db'))
elif accion == 'verificar':
    archivo = os.environ.get('DOGGER_BACKUP_ARCHIVO', '')
    if not archivo:
        raise SystemExit('Falta DOGGER_BACKUP_ARCHIVO.')
    call_command('verificar_backup', archivo)
elif accion == 'migrar':
    call_command('migrate', interactive=False)
elif accion == 'check':
    call_command('check')
else:
    raise SystemExit('DOGGER_BACKUP_ACTION no reconocida.')
