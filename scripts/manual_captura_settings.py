"""Configuración temporal exclusiva para preparar capturas del manual."""
import os
from pathlib import Path
from tempfile import gettempdir

os.environ["DJANGO_DEBUG"] = "True"
os.environ["SMOKE_TEST_SQLITE"] = "True"
os.environ["DJANGO_SECRET_KEY"] = "manual-aislado-solo-demostracion"
from config.settings import *  # noqa: F403

_directorio = Path(os.environ["DOGGER_CAPTURAS_TEMP"]).resolve()
if _directorio.parent != Path(gettempdir()).resolve() or not _directorio.name.startswith("dogger-capturas-"):
    raise RuntimeError("Las capturas requieren un directorio temporal exclusivo")
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": _directorio / "demo.sqlite3"}}
MEDIA_ROOT = _directorio / "media"
GLPI = {"enabled": False}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
EMAIL_HOST_USER = ""
EMAIL_HOST_PASSWORD = ""
DOGGER_FONDO_ASINCRONO = False
DOGGER_FONDO_DURABLE = False
