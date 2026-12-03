"""Comprobación funcional y medición del resumen de calificaciones."""
import statistics
import time

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.tickets.models import CalificacionTecnico
from apps.tickets.views import _calificacion_de


class RendimientoCalificacionTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuario = get_user_model()
        cls.tecnico = usuario.objects.create_user("perf-valorado@example.test", "Técnico", "x", rol="tecnico")
        for numero, valor in enumerate((1, 1, -1)):
            votante = usuario.objects.create_user(f"perf-voto-{numero}@example.test", "Votante", "x", rol="usuario")
            CalificacionTecnico.objects.create(tecnico=cls.tecnico, usuario=votante, valor=valor)

    def test_resumen_y_medicion(self):
        with CaptureQueriesContext(connection) as consultas:
            resumen = _calificacion_de(self.tecnico)
        total_consultas = len(consultas)
        muestras = []
        for _ in range(20):
            inicio = time.perf_counter()
            _calificacion_de(self.tecnico)
            muestras.append((time.perf_counter() - inicio) * 1000)
        print(f"CALIFICACION n=20 media_ms={statistics.mean(muestras):.2f} p95_ms={sorted(muestras)[18]:.2f} consultas={total_consultas}")
        self.assertEqual(total_consultas, 3)
        self.assertEqual((resumen["me_gusta"], resumen["no_me_gusta"], resumen["total"], resumen["balance"]), (2, 1, 3, 1))
        self.assertEqual(resumen["aprobacion"], 67)
