from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.tickets.models import Ticket


class CodigoConsultasTest(TestCase):
    def test_sin_historial_y_punto_sin_dos_letras(self):
        self.assertEqual(Ticket(solicitante_punto="7")._generar_codigo(), "DG-XX-0001")

    def test_historial_y_conteo_se_leen_una_vez(self):
        Ticket.objects.create(codigo="HD-0120", titulo="Anterior", solicitante_nombre="Prueba")
        eliminado = Ticket.objects.create(codigo="externo", titulo="Otro", solicitante_nombre="Prueba")
        Ticket.con_eliminados.filter(pk=eliminado.pk).update(eliminado_en=timezone.now())
        nuevo = Ticket(titulo="Nuevo", solicitante_nombre="Prueba", solicitante_punto="Bogotá")
        with CaptureQueriesContext(connection) as consultas:
            codigo = nuevo._generar_codigo()
        self.assertEqual(codigo, "DG-BO-0121")
        self.assertEqual(len(consultas), 1)

    def test_el_total_incluye_codigos_no_reconocidos(self):
        for numero in range(3):
            Ticket.objects.create(codigo=f"EXT-{numero}", titulo="Otro", solicitante_nombre="Prueba")
        nuevo = Ticket(titulo="Nuevo", solicitante_nombre="Prueba")
        self.assertEqual(nuevo._generar_codigo(), "DG-XX-0004")

    def test_sufijo_maximo_no_puede_desbordarse(self):
        Ticket.objects.create(codigo="HD-999999", titulo="Límite", solicitante_nombre="Prueba")
        with self.assertRaisesRegex(ValueError, "capacidad"):
            Ticket()._generar_codigo()

    def test_formato_historico_mayor_incluye_eliminados(self):
        Ticket.objects.create(codigo="hd-0099", titulo="Uno", solicitante_nombre="Prueba")
        antiguo = Ticket.objects.create(codigo="DG-ME-0250", titulo="Dos", solicitante_nombre="Prueba")
        Ticket.con_eliminados.filter(pk=antiguo.pk).update(eliminado_en=timezone.now())
        Ticket.objects.create(codigo="DG-X-8000", titulo="Inválido", solicitante_nombre="Prueba")
        self.assertEqual(Ticket(solicitante_punto="Medellín")._generar_codigo(), "DG-ME-0251")

    def test_codigo_explicito_duplicado_se_rechaza_sin_corromper_transaccion(self):
        Ticket.objects.create(codigo="HD-0042", titulo="Uno", solicitante_nombre="Prueba")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ticket.objects.create(codigo="HD-0042", titulo="Duplicado", solicitante_nombre="Prueba")
        self.assertEqual(Ticket.con_eliminados.filter(codigo="HD-0042").count(), 1)

    def test_generacion_en_transaccion_revertida_no_guarda_ticket(self):
        with self.assertRaisesRegex(RuntimeError, "revertir"), transaction.atomic():
            Ticket.objects.create(titulo="Temporal", solicitante_nombre="Prueba")
            raise RuntimeError("revertir")
        self.assertFalse(Ticket.con_eliminados.filter(titulo="Temporal").exists())

    def test_borrado_fisico_del_ultimo_codigo_permita_reutilizacion_actual(self):
        ticket = Ticket.objects.create(codigo="DG-BO-0005", titulo="Uno", solicitante_nombre="Prueba")
        self.assertEqual(Ticket(solicitante_punto="Bogotá")._generar_codigo(), "DG-BO-0006")
        ticket.delete()
        self.assertEqual(Ticket(solicitante_punto="Bogotá")._generar_codigo(), "DG-BO-0001")

    def test_dos_reservas_sin_guardar_pueden_repetir_el_consecutivo(self):
        # Caracteriza el algoritmo actual: no es una garantía de concurrencia.
        primera = Ticket(solicitante_punto="Bogotá")._generar_codigo()
        segunda = Ticket(solicitante_punto="Medellín")._generar_codigo()
        self.assertEqual((primera, segunda), ("DG-BO-0001", "DG-ME-0001"))

    def test_reversion_actual_permita_reutilizar_codigo_emitido(self):
        codigo = None
        with self.assertRaisesRegex(RuntimeError, "revertir"), transaction.atomic():
            ticket = Ticket.objects.create(titulo="Temporal", solicitante_nombre="Prueba", solicitante_punto="Bogotá")
            codigo = ticket.codigo
            raise RuntimeError("revertir")
        self.assertEqual(Ticket(solicitante_punto="Bogotá")._generar_codigo(), codigo)
