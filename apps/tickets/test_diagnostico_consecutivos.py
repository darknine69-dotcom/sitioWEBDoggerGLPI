from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase
from django.utils import timezone

from apps.tickets.models import Ticket


class DiagnosticoConsecutivosTest(TestCase):
    def setUp(self):
        # El diagnóstico analiza códigos históricos previos a la restricción.
        self.historico = MigrationExecutor(connection).loader.project_state().apps.get_model("tickets", "Ticket")

    def test_detecta_duplicados_globales_y_eliminados_sin_modificar(self):
        uno = self.historico.objects.create(codigo="DG-BO-0001", titulo="Uno", solicitante_nombre="Prueba")
        dos = self.historico.objects.create(codigo="DG-ME-0001", titulo="Dos", solicitante_nombre="Prueba")
        self.historico.objects.create(codigo="HD-0020", titulo="Mayor", solicitante_nombre="Prueba")
        self.historico.objects.create(codigo="externo", titulo="Otro", solicitante_nombre="Prueba")
        Ticket.con_eliminados.filter(pk=dos.pk).update(eliminado_en=timezone.now())
        salida = StringIO()
        with self.assertNumQueries(1):
            call_command("diagnosticar_consecutivos", stdout=salida)
        texto = salida.getvalue()
        self.assertIn("Tickets: 4", texto)
        self.assertIn("Códigos no reconocidos: 1", texto)
        self.assertIn("Mayor consecutivo verificable: 20", texto)
        self.assertIn("Consecutivos duplicados: 1", texto)
        self.assertIn(f"Consecutivo 1: tickets {uno.pk}, {dos.pk}", texto)
        self.assertEqual(Ticket.con_eliminados.count(), 4)

    def test_limite_valida_y_puede_ocultar_identificadores(self):
        for codigo in ("DG-BO-0001", "DG-ME-0001"):
            self.historico.objects.create(codigo=codigo, titulo="Prueba", solicitante_nombre="Prueba")
        salida = StringIO()
        call_command("diagnosticar_consecutivos", max_ejemplos=0, stdout=salida)
        self.assertIn("Consecutivos duplicados: 1", salida.getvalue())
        self.assertNotIn("Consecutivo 1: tickets", salida.getvalue())
        with self.assertRaises(CommandError):
            call_command("diagnosticar_consecutivos", max_ejemplos=101, stdout=StringIO())
