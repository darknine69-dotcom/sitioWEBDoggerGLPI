"""Línea base optativa del generador; nunca usar contra la base habitual."""
import math
import os
import statistics
import time
from unittest import skipUnless

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from apps.tickets.models import SecuenciaConsecutivo
from apps.tickets.services.consecutivos import reservar_consecutivo


@skipUnless(os.getenv("DOGGER_BENCHMARK_CODIGOS") == "1" and os.getenv("SMOKE_TEST_SQLITE") == "1", "Solo benchmark SQLite aislado y optativo")
class BenchmarkCodigoTest(TransactionTestCase):
    def test_generador(self):
        self.assertEqual(connection.vendor, "sqlite")
        self.assertTrue(str(connection.settings_dict["NAME"]).startswith("file:memorydb_"))
        cantidad = int(os.getenv("DOGGER_BENCHMARK_TICKETS", "100"))
        muestras = int(os.getenv("DOGGER_BENCHMARK_MUESTRAS", "100"))
        self.assertIn(cantidad, (100, 1000, 10000))
        self.assertGreaterEqual(muestras, 100)
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        historico = MigrationExecutor(connection).loader.project_state().apps.get_model("tickets", "Ticket")
        for indice in range(cantidad):
            historico.objects.create(codigo=f"EXT-{indice:05d}", titulo="Prueba", solicitante_nombre="Prueba")
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(reservar_consecutivo(), 1)
        tiempos = []
        cpu = time.process_time()
        for _ in range(muestras):
            inicio = time.perf_counter()
            reservar_consecutivo()
            tiempos.append((time.perf_counter() - inicio) * 1000)
        cpu_ms = (time.process_time() - cpu) * 1000 / muestras
        tiempos.sort()
        percentil = lambda p: tiempos[math.ceil(p * muestras) - 1]
        print(f"CODIGO tickets={cantidad} n={muestras} media_ms={statistics.mean(tiempos):.3f} p50_ms={percentil(.5):.3f} p95_ms={percentil(.95):.3f} p99_ms={percentil(.99):.3f} cpu_ms={cpu_ms:.3f} consultas={len(consultas)}")
