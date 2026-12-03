"""Línea base optativa del generador; nunca usar contra la base habitual."""
import math
import os
import statistics
import time
from unittest import skipUnless

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.tickets.models import Ticket


@skipUnless(os.getenv("DOGGER_BENCHMARK_CODIGOS") == "1" and os.getenv("SMOKE_TEST_SQLITE") == "1", "Solo benchmark SQLite aislado y optativo")
class BenchmarkCodigoTest(TestCase):
    def test_generador(self):
        self.assertEqual(connection.vendor, "sqlite")
        self.assertTrue(str(connection.settings_dict["NAME"]).startswith("file:memorydb_"))
        cantidad = int(os.getenv("DOGGER_BENCHMARK_TICKETS", "100"))
        muestras = int(os.getenv("DOGGER_BENCHMARK_MUESTRAS", "100"))
        self.assertIn(cantidad, (100, 1000, 10000))
        self.assertGreaterEqual(muestras, 100)
        for indice in range(cantidad):
            Ticket.objects.create(codigo=f"EXT-{indice:05d}", titulo="Prueba", solicitante_nombre="Prueba")
        candidato = Ticket(solicitante_punto="Bogotá")
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(candidato._generar_codigo(), f"DG-BO-{cantidad + 1:04d}")
        tiempos = []
        cpu = time.process_time()
        for _ in range(muestras):
            inicio = time.perf_counter()
            candidato._generar_codigo()
            tiempos.append((time.perf_counter() - inicio) * 1000)
        cpu_ms = (time.process_time() - cpu) * 1000 / muestras
        tiempos.sort()
        percentil = lambda p: tiempos[math.ceil(p * muestras) - 1]
        print(f"CODIGO tickets={cantidad} n={muestras} media_ms={statistics.mean(tiempos):.3f} p50_ms={percentil(.5):.3f} p95_ms={percentil(.95):.3f} p99_ms={percentil(.99):.3f} cpu_ms={cpu_ms:.3f} consultas={len(consultas)}")
