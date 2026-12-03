from django.db import connection
import re
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from apps.tickets.models import SecuenciaConsecutivo, Ticket
from apps.tickets.services.consecutivos import (
    ReservaConsecutivoNoDisponible, crear_ticket_con_reserva, reservar_consecutivo,
)
from apps.tickets.test_helpers import crear_ticket_prueba


class CodigoConsultasTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})

    def test_sin_historial_y_punto_sin_dos_letras(self):
        ticket = crear_ticket_prueba(titulo="Uno", solicitante_punto="7")
        self.assertEqual(ticket.codigo, "DG-XX-0001")

    def test_reserva_no_consulta_historial(self):
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(reservar_consecutivo(), 1)
        tabla = Ticket._meta.db_table.lower()
        patron = re.compile(r'\b(?:from|join|update)\s+["`\[]?' + re.escape(tabla) + r'["`\]]?(?:\s|$)', re.I)
        self.assertFalse(any(patron.search(q["sql"]) for q in consultas))

    def test_prefijos_comparten_secuencia_global(self):
        uno = crear_ticket_prueba(titulo="Uno", solicitante_punto="Bogotá")
        dos = crear_ticket_prueba(titulo="Dos", solicitante_punto="Medellín")
        self.assertEqual((uno.codigo, dos.codigo), ("DG-BO-0001", "DG-ME-0002"))

    def test_sufijo_maximo_no_puede_desbordarse(self):
        SecuenciaConsecutivo.objects.filter(pk=1).update(ultimo=999999)
        with self.assertRaises(ReservaConsecutivoNoDisponible):
            reservar_consecutivo()

    def test_eliminacion_y_restauracion_conservan_identidad(self):
        ticket = crear_ticket_prueba(titulo="Uno")
        identidad = ticket.codigo, ticket.consecutivo_global
        ticket.mandar_a_la_papelera()
        ticket.restaurar()
        ticket.refresh_from_db()
        self.assertEqual((ticket.codigo, ticket.consecutivo_global), identidad)

    def test_codigo_explicito_se_rechaza(self):
        with self.assertRaises(ValueError):
            Ticket.objects.create(codigo="HD-0042", titulo="Uno")

    def test_fallo_de_creacion_revierte_ticket(self):
        ticket = Ticket(titulo="Temporal")
        with self.assertRaisesRegex(RuntimeError, "revertir"):
            with crear_ticket_con_reserva(ticket):
                raise RuntimeError("revertir")
        self.assertFalse(Ticket.con_eliminados.filter(titulo="Temporal").exists())

    def test_borrado_fisico_no_reutiliza(self):
        ticket = crear_ticket_prueba(titulo="Uno")
        numero = ticket.consecutivo_global
        ticket.delete()
        self.assertGreater(crear_ticket_prueba(titulo="Dos").consecutivo_global, numero)

    def test_reservas_sin_guardar_son_distintas(self):
        self.assertEqual((reservar_consecutivo(), reservar_consecutivo()), (1, 2))

    def test_reversion_no_reutiliza_codigo_emitido(self):
        ticket = Ticket(titulo="Temporal", solicitante_punto="Bogotá")
        with self.assertRaisesRegex(RuntimeError, "revertir"):
            with crear_ticket_con_reserva(ticket):
                raise RuntimeError("revertir")
        otro = crear_ticket_prueba(titulo="Otro", solicitante_punto="Bogotá")
        self.assertGreater(otro.consecutivo_global, ticket.consecutivo_global)
