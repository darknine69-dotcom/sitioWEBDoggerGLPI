"""Runner optativo de regresión con SQLite de prueba y HTTP externo bloqueado."""
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import override_settings
from django.test.runner import DiscoverRunner
from django.conf import settings
from requests.exceptions import ConnectionError


class RunnerSinRed(DiscoverRunner):
    def run_tests(self, test_labels, **kwargs):
        if os.getenv("SMOKE_TEST_SQLITE") != "1":
            raise RuntimeError("Este runner exige SMOKE_TEST_SQLITE=1")
        bases = settings.DATABASES
        if (set(bases) != {"default"}
                or bases["default"]["ENGINE"] != "django.db.backends.sqlite3"
                or bases["default"].get("TEST", {}).get("NAME") is not None):
            raise RuntimeError("Este runner exige una única base SQLite de prueba en memoria")
        with TemporaryDirectory(prefix="dogger-regresion-media-") as media:
            with override_settings(MEDIA_ROOT=media), \
                    patch("requests.sessions.Session.request", side_effect=ConnectionError("Red deshabilitada en regresión aislada")), \
                    patch("socket.socket.connect", side_effect=OSError("Red deshabilitada en regresión aislada")):
                return super().run_tests(test_labels, **kwargs)
