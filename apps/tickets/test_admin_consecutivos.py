from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase
from django.urls import reverse

from apps.tickets.models import ReservaConsecutivo, SecuenciaConsecutivo, Ticket


class AdminConsecutivosTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        self.admin = get_user_model().objects.create_superuser("admin-consecutivos@example.test", "Admin", "clave")
        self.client.force_login(self.admin)
        self.url = reverse("admin:tickets_ticket_add")

    def datos(self):
        return {"titulo": "Admin", "descripcion": "Detalle", "prioridad": "media", "estado": "abierto",
                "modo": "web", "solicitante_nombre": "Prueba", "solicitante_punto": "Bogotá",
                "adjuntos-TOTAL_FORMS": "0", "adjuntos-INITIAL_FORMS": "0", "adjuntos-MIN_NUM_FORMS": "0", "adjuntos-MAX_NUM_FORMS": "1000",
                "comentarios-TOTAL_FORMS": "0", "comentarios-INITIAL_FORMS": "0", "comentarios-MIN_NUM_FORMS": "0", "comentarios-MAX_NUM_FORMS": "1000", "_save": "Guardar"}

    def test_alta_admin_reserva_fuera_de_atomic_requests(self):
        with patch.dict(connection.settings_dict, {"ATOMIC_REQUESTS": True}):
            respuesta = self.client.post(self.url, self.datos())
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, "context", None))
        ticket = Ticket.objects.get()
        self.assertEqual((ticket.codigo, ticket.consecutivo_global), ("DG-BO-0001", 1))
        self.assertIsNotNone(ticket.ans_limite_original)
        self.assertTrue(ReservaConsecutivo.objects.get(consecutivo=1).consumida)

    def test_fallo_en_relaciones_revierte_ticket_y_conserva_reserva(self):
        from apps.tickets.admin import TicketAdmin
        with patch.object(TicketAdmin, "save_related", side_effect=RuntimeError("fallo relacionado")):
            with self.assertRaisesRegex(RuntimeError, "fallo relacionado"):
                self.client.post(self.url, self.datos())
        self.assertFalse(Ticket.objects.exists())
        self.assertTrue(ReservaConsecutivo.objects.get(consecutivo=1).consumida)
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 1)

    def test_edicion_no_reserva_otro_consecutivo(self):
        self.assertEqual(self.client.post(self.url, self.datos()).status_code, 302)
        ticket = Ticket.objects.get()
        datos = self.datos()
        datos["titulo"] = "Editado"
        respuesta = self.client.post(reverse("admin:tickets_ticket_change", args=[ticket.pk]), datos)
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, "context", None))
        ticket.refresh_from_db()
        self.assertEqual((ticket.titulo, ticket.consecutivo_global), ("Editado", 1))
        self.assertEqual(ReservaConsecutivo.objects.count(), 1)
