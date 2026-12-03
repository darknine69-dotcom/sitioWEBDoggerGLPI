from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class ComandoLotesTest(SimpleTestCase):
    @patch("apps.tickets.management.commands.procesar_tareas.procesar_una", side_effect=[1, 2, 3])
    def test_predeterminado_sigue_procesando_una(self, procesar):
        call_command("procesar_tareas", stdout=StringIO())
        self.assertEqual(procesar.call_count, 1)

    @patch("apps.tickets.management.commands.procesar_tareas.procesar_una", side_effect=[1, 2, None])
    def test_lote_se_detiene_si_la_cola_esta_vacia(self, procesar):
        salida = StringIO()
        call_command("procesar_tareas", max_tareas=5, stdout=salida)
        self.assertEqual(procesar.call_count, 3)
        self.assertIn("Tarea procesada: 1", salida.getvalue())
        self.assertIn("Tarea procesada: 2", salida.getvalue())

    @patch("apps.tickets.management.commands.procesar_tareas.time.monotonic", side_effect=[0, 51])
    @patch("apps.tickets.management.commands.procesar_tareas.procesar_una", return_value=1)
    def test_limite_impide_iniciar_siguiente_tarea(self, procesar, reloj):
        call_command("procesar_tareas", max_tareas=3, limite_segundos=50, stdout=StringIO())
        self.assertEqual(procesar.call_count, 1)

    def test_limites_invalidos_se_rechazan(self):
        for opciones in ({"max_tareas": 0}, {"limite_segundos": 0}, {"loop": True, "max_tareas": 2}):
            with self.subTest(opciones=opciones), self.assertRaises(CommandError):
                call_command("procesar_tareas", stdout=StringIO(), **opciones)
