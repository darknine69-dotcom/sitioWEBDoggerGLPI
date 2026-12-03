from io import StringIO
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.test import TransactionTestCase

from apps.tickets.models import ReservaConsecutivo, SecuenciaConsecutivo, Ticket
from apps.tickets.services.consecutivos import ReservaConsecutivoNoDisponible, consumir_reserva_identificada
from apps.tickets.services.transiciones_ans import crear_tickets_ans


class LoteConsecutivosTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.update_or_create(pk=1, defaults={"ultimo": 0})

    def test_lote_reserva_antes_de_transaccion_y_conserva_ans(self):
        tickets = [Ticket(titulo="Uno", solicitante_nombre="Prueba", solicitante_punto="Bogotá"), Ticket(titulo="Dos", solicitante_nombre="Prueba", solicitante_punto="Medellín")]
        with patch("apps.tickets.models.TicketQuerySet.iterator", side_effect=AssertionError("Recorrido anterior")):
            crear_tickets_ans(tickets)
        self.assertEqual(set(Ticket.objects.values_list("codigo", "consecutivo_global")), {("DG-BO-0001", 1), ("DG-ME-0002", 2)})
        self.assertTrue(all(t.ans_limite_original for t in tickets))
        self.assertEqual(ReservaConsecutivo.objects.filter(consumida=True).count(), 2)

    def test_fallo_del_segundo_revierte_lote_no_las_reservas(self):
        tickets = [Ticket(titulo="Uno", solicitante_nombre="Prueba"), Ticket(titulo="Dos", solicitante_nombre="Prueba")]
        original = Ticket._insertar_desde_servicio

        def guardar(ticket, *args, **kwargs):
            if ticket.titulo == "Dos":
                raise RuntimeError("fallo simulado")
            return original(ticket, *args, **kwargs)

        with patch.object(Ticket, "_insertar_desde_servicio", guardar), self.assertRaisesRegex(RuntimeError, "fallo simulado"):
            crear_tickets_ans(tickets)
        self.assertEqual(Ticket.objects.count(), 0)
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 2)
        reservas = list(ReservaConsecutivo.objects.order_by("consecutivo"))
        self.assertEqual([r.consumida for r in reservas], [True, True])
        for reserva in reservas:
            with self.assertRaises(ReservaConsecutivoNoDisponible):
                consumir_reserva_identificada(reserva.identidad, reserva.operacion, reserva.consecutivo)
        crear_tickets_ans([Ticket(titulo="Reintento", solicitante_nombre="Prueba")])
        self.assertEqual(Ticket.objects.get().consecutivo_global, 3)

    def test_ticket_duplicado_rechazado_antes_de_reservar(self):
        ticket = Ticket(titulo="Duplicado", solicitante_nombre="Prueba")
        with self.assertRaisesRegex(ValueError, "mismo ticket"):
            crear_tickets_ans([ticket, ticket])
        self.assertFalse(ReservaConsecutivo.objects.exists())

    def test_reserva_duplicada_no_inserta_lote(self):
        from apps.tickets.services.consecutivos import crear_reserva_identificada
        from uuid import uuid4

        reserva = crear_reserva_identificada(uuid4())
        tickets = [Ticket(titulo="Uno"), Ticket(titulo="Dos")]
        with patch("apps.tickets.services.consecutivos.crear_reserva_identificada", return_value=reserva):
            with self.assertRaises(ReservaConsecutivoNoDisponible):
                crear_tickets_ans(tickets)
        self.assertFalse(Ticket.objects.exists())
        reserva.refresh_from_db()
        self.assertTrue(reserva.consumida)

    def test_comando_carga_reserva_para_cada_ticket(self):
        cliente = MagicMock()
        cliente.get.return_value.status_code = 200
        with patch.dict("os.environ", {"DOGGER_CARGA": "1"}), \
                patch("apps.tickets.management.commands.carga.Client", return_value=cliente), \
                patch("apps.tickets.management.commands.carga.Command._limpiar"), \
                patch("apps.tickets.models.TicketQuerySet.iterator", side_effect=AssertionError("Recorrido anterior")):
            call_command("carga", hilos=1, peticiones=1, stdout=StringIO())
        self.assertEqual(Ticket.objects.count(), 5)
        self.assertEqual(set(Ticket.objects.values_list("consecutivo_global", flat=True)), {1, 2, 3, 4, 5})
