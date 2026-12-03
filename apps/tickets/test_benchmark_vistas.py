"""Medición local optativa: no usar como referencia de producción."""
import math
import os
import re
import statistics
import time
import tracemalloc
from collections import Counter
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from requests.exceptions import ConnectionError

from apps.tickets.models import Ticket


@skipUnless(os.getenv("DOGGER_BENCHMARK_LOCAL") == "1" and os.getenv("SMOKE_TEST_SQLITE") == "1", "Medición local optativa solo con SQLite de prueba")
@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}, DOGGER_FONDO_ASINCRONO=False, DOGGER_FONDO_DURABLE=False)
class BenchmarkVistasLocal(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuarios = {}
        for rol in ("admin", "tecnico", "observador", "usuario"):
            cls.usuarios[rol] = get_user_model().objects.create_user(
                f"benchmark-{rol}@example.test", f"Prueba {rol}", "x", rol=rol
            )
        for numero in range(int(os.getenv("DOGGER_BENCHMARK_TICKETS", "20"))):
            Ticket.objects.create(codigo=f"BM-{numero:04d}", titulo=f"Prueba {numero}",
                                  solicitante_nombre="Prueba", solicitante_email=cls.usuarios["usuario"].email,
                                  tecnico_asignado=cls.usuarios["tecnico"] if numero % 2 else None)

    def test_medir_vistas_permitidas(self):
        vistas = {
            "admin": ("tickets:dashboard", "tickets:lista", "tickets:usuarios", "tickets:reportes", "tickets:categorias_arbol", "tickets:monitoreo_admin", "tickets:papelera", "programador:panel_programador"),
            "tecnico": ("tickets:panel_tecnico", "tickets:mis_tickets", "tickets:tec_monitoreo", "programador:panel_programador"),
            "observador": ("tickets:obs_panel", "tickets:obs_usuarios", "tickets:obs_mi_lista", "tickets:obs_monitoreo", "tickets:obs_zonas"),
            "usuario": ("tickets:mi_panel", "tickets:mi_papelera", "tickets:categorias_publico"),
        }
        muestras = int(os.getenv("DOGGER_BENCHMARK_MUESTRAS", "10"))
        filtrar = set(filter(None, os.getenv("DOGGER_BENCHMARK_VISTAS", "").split(",")))
        medir_memoria = os.getenv("DOGGER_BENCHMARK_MEMORIA", "1") == "1"
        self.assertGreaterEqual(muestras, 2)
        with patch("requests.sessions.Session.request", side_effect=ConnectionError("Red deshabilitada en benchmark")):
            for rol, nombres in vistas.items():
                self.client.force_login(self.usuarios[rol])
                for nombre in nombres:
                    if filtrar and f"{rol}/{nombre}" not in filtrar:
                        continue
                    url = reverse(nombre)
                    inicial = self.client.get(url)
                    if inicial.status_code != 200:
                        print(f"BENCH {rol} {nombre} estado={inicial.status_code} omitida")
                        continue
                    with CaptureQueriesContext(connection) as consultas:
                        respuesta = self.client.get(url)
                    numero_consultas = len(consultas)
                    self.assertGreater(numero_consultas, 0, f"No se capturaron consultas para {nombre}")
                    patrones = Counter(re.sub(r"\b\d+\b", "?", re.sub(r"'[^']*'", "?", q["sql"])) for q in consultas)
                    duplicadas = sum(n - 1 for n in patrones.values() if n > 1)
                    if os.getenv("DOGGER_BENCHMARK_SQL") == "1":
                        exactas = Counter(q["sql"] for q in consultas)
                        for sql, cantidad in exactas.most_common(5):
                            if cantidad > 1:
                                limpio = re.sub(r"'[^']*'", "?", sql)
                                print(f"SQL_EXACTO {rol} {nombre} veces={cantidad} {limpio[:550]}")
                        for sql, cantidad in patrones.most_common(5):
                            if cantidad > 1:
                                print(f"SQL_REPETIDO {rol} {nombre} veces={cantidad} {sql[:350]}")
                    self.assertEqual(respuesta.status_code, 200)
                    tiempos = []
                    if medir_memoria:
                        tracemalloc.start()
                    cpu_inicio = time.process_time()
                    for _ in range(muestras):
                        inicio = time.perf_counter()
                        respuesta = self.client.get(url)
                        tiempos.append((time.perf_counter() - inicio) * 1000)
                        self.assertEqual(respuesta.status_code, 200)
                    cpu_ms = (time.process_time() - cpu_inicio) * 1000 / muestras
                    pico = 0
                    if medir_memoria:
                        _, pico = tracemalloc.get_traced_memory()
                        tracemalloc.stop()
                    tiempos.sort()
                    p50 = tiempos[math.ceil(.50 * len(tiempos)) - 1]
                    p95 = tiempos[math.ceil(.95 * len(tiempos)) - 1]
                    p99 = tiempos[math.ceil(.99 * len(tiempos)) - 1]
                    memoria = f"{pico / 1024:.1f}" if medir_memoria else "no_medido"
                    print(f"BENCH {rol} {nombre} n={muestras} media_ms={statistics.mean(tiempos):.2f} p50_ms={p50:.2f} p95_ms={p95:.2f} p99_ms={p99:.2f} consultas={numero_consultas} patrones_repetidos={duplicadas} cpu_ms={cpu_ms:.2f} pico_kib={memoria}")
