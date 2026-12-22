"""Entrada para cPanel/Cron. FCM sigue sujeto a FCM_ENABLED y al entorno privado."""
import os
import sys
from pathlib import Path

raiz = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(raiz))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

import django
django.setup()
from django.core.management import call_command
call_command('procesar_notificaciones_fcm')
