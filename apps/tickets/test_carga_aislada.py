"""Carga optativa y pequeña: exclusivamente SQLite de prueba, sin red externa."""
import math
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse
from requests.exceptions import ConnectionError

from apps.tickets.models import Ticket


@skipUnless(os.getenv("DOGGER_CARGA_LOCAL") == "1" and os.getenv("SMOKE_TEST_SQLITE") == "1", "Carga optativa limitada a SQLite de prueba")
@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}, DOGGER_FONDO_ASINCRONO=False, DOGGER_FONDO_DURABLE=False)
class CargaLocalAisladaTest(TransactionTestCase):
    def test_cuatro_roles_concurrentes(self):
        self.assertEqual(connection.vendor, "sqlite")
        self.assertTrue(str(connection.settings_dict["NAME"]).startswith("file:memorydb_"), "Se requiere base SQLite temporal en memoria")
        rutas = {"admin": "tickets:dashboard", "tecnico": "tickets:panel_tecnico", "observador": "tickets:obs_panel", "usuario": "tickets:mi_panel"}
        usuarios = {rol: get_user_model().objects.create_user(f"carga-{rol}@example.test", f"Carga {rol}", "x", rol=rol) for rol in rutas}
        for numero in range(100):
            Ticket.objects.create(codigo=f"CARGA-{numero:04d}", titulo=f"Carga {numero}", solicitante_nombre="Prueba", solicitante_email=usuarios["usuario"].email, tecnico_asignado=usuarios["tecnico"] if numero % 2 else None)
        cookies = {}
        for rol, usuario in usuarios.items():
            cliente = Client()
            cliente.force_login(usuario)
            cookies[rol] = cliente.cookies.copy()
        barrera = Barrier(len(rutas), timeout=30)

        def peticiones(rol):
            close_old_connections()
            cliente = Client()
            cliente.raise_request_exception = False
            cliente.cookies = cookies[rol]
            barrera.wait()
            medidas = []
            try:
                for _ in range(5):
                    inicio = time.perf_counter()
                    respuesta = cliente.get(reverse(rutas[rol]))
                    medidas.append((respuesta.status_code, (time.perf_counter() - inicio) * 1000))
                return rol, medidas
            finally:
                close_old_connections()

        with patch("requests.sessions.Session.request", side_effect=ConnectionError("Red externa deshabilitada")):
            inicio = time.perf_counter()
            with ThreadPoolExecutor(max_workers=len(rutas)) as ejecutor:
                resultados = list(ejecutor.map(peticiones, rutas))
            total = time.perf_counter() - inicio
        for rol, medidas in resultados:
            tiempos = sorted(ms for _, ms in medidas)
            print(f"CARGA rol={rol} n={len(tiempos)} media_ms={statistics.mean(tiempos):.2f} p95_ms={tiempos[math.ceil(.95 * len(tiempos)) - 1]:.2f} estados={[estado for estado, _ in medidas]}")
            self.assertTrue(all(estado == 200 for estado, _ in medidas), rol)
        print(f"CARGA total_peticiones=20 segundos={total:.2f} peticiones_s={20 / total:.2f}")
