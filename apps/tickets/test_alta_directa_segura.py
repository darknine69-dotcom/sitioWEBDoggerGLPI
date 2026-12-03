from django.test import TransactionTestCase

from apps.tickets.models import Ticket, SecuenciaConsecutivo
from apps.tickets.services.consecutivos import crear_ticket_con_reserva
from apps.tickets.services.transiciones_ans import crear_tickets_ans


class AltaDirectaSeguraTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.update_or_create(pk=1, defaults={"ultimo": 0})

    def test_save_directo_sin_reserva_es_rechazado(self):
        ticket = Ticket(titulo="Alta directa", solicitante_nombre="Prueba")
        with self.assertRaises(ValueError):
            ticket.save()
        self.assertFalse(Ticket.con_eliminados.exists())

    def test_save_base_directo_es_rechazado(self):
        with self.assertRaises(ValueError):
            Ticket(titulo="Directo", codigo="DG-BO-0001").save_base()

    def test_insercion_interna_sin_capacidad_es_rechazada(self):
        with self.assertRaises((TypeError, ValueError)):
            Ticket(titulo="Directo")._insertar_desde_servicio(None, using="default")

    def test_capacidad_no_puede_construirse_por_interfaz_ordinaria(self):
        from apps.tickets.services.consecutivos import _CapacidadInsercion
        with self.assertRaises(ValueError):
            _CapacidadInsercion(Ticket(), None, "default")

    def test_capacidad_es_de_un_solo_uso_y_no_transferible(self):
        from apps.tickets.services.consecutivos import _preparar_ticket_con_reserva_identificada
        original = Ticket(titulo="Original")
        capacidad = _preparar_ticket_con_reserva_identificada(original)
        with self.assertRaises(ValueError):
            Ticket(titulo="Otro")._insertar_desde_servicio(capacidad, using="default")
        with self.assertRaises(ValueError):
            original._insertar_desde_servicio(capacidad, using="default")

    def test_creacion_legitima_y_ans(self):
        ticket = Ticket(titulo="Legítimo", solicitante_punto="Bogotá")
        with crear_ticket_con_reserva(ticket):
            self.assertEqual(ticket.codigo, "DG-BO-0001")
            self.assertIsNotNone(ticket.ans_limite_original)
        self.assertEqual(Ticket.objects.get().consecutivo_global, 1)

    def test_lote_exitoso_y_rollback(self):
        from unittest.mock import patch

        tickets = [Ticket(titulo="Uno", solicitante_punto="Bogotá"), Ticket(titulo="Dos", solicitante_punto="Medellín")]
        original = Ticket._insertar_desde_servicio

        def insertar(ticket, *args, **kwargs):
            if ticket.titulo == "Dos":
                raise RuntimeError("fallo simulado")
            return original(ticket, *args, **kwargs)

        with patch.object(Ticket, "_insertar_desde_servicio", insertar), self.assertRaisesRegex(RuntimeError, "fallo simulado"):
            crear_tickets_ans(tickets)
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 2)
        nuevos = [Ticket(titulo="Tres", solicitante_punto="Bogotá"), Ticket(titulo="Cuatro", solicitante_punto="Medellín")]
        crear_tickets_ans(nuevos)
        self.assertEqual(set(Ticket.objects.values_list("codigo", flat=True)), {"DG-BO-0003", "DG-ME-0004"})
