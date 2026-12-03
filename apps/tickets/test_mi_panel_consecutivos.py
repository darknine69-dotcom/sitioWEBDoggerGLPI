from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.urls import resolve, reverse

from apps.tickets.models import ReservaConsecutivo, SecuenciaConsecutivo, Ticket


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}, DOGGER_FONDO_ASINCRONO=False, DOGGER_FONDO_DURABLE=False)
class MiPanelConsecutivosTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.update_or_create(pk=1, defaults={"ultimo": 0})
        usuario = get_user_model().objects.create_user("flujo@example.test", "Prueba", "x", rol="usuario")
        self.client.force_login(usuario)
        self.url = reverse("tickets:mi_panel")

    def datos(self, punto):
        return {"titulo": "Falla de impresora", "descripcion": "La impresora no responde", "solicitante_nombre": "Prueba", "solicitante_punto": punto}

    def test_vista_no_esta_envuelta_por_atomic_requests(self):
        self.assertIn("default", resolve(self.url).func._non_atomic_requests)

    def test_altas_reales_prefijos_distintos_no_recorren_historial(self):
        with patch("apps.tickets.models.TicketQuerySet.iterator", side_effect=AssertionError("No debe recorrerse el historial")), \
                patch("apps.tickets.views._auto_asignar_tecnico"), \
                patch("apps.tickets.views._sincronizar_ticket_nuevo"), \
                patch("apps.tickets.views.notificar_ticket_creado"):
            self.assertEqual(self.client.post(self.url, self.datos("Bogotá")).status_code, 302)
            self.assertEqual(self.client.post(self.url, self.datos("Medellín")).status_code, 302)
        self.assertEqual(set(Ticket.objects.values_list("codigo", "consecutivo_global")), {("DG-BO-0001", 1), ("DG-ME-0002", 2)})
        self.assertEqual(ReservaConsecutivo.objects.filter(consumida=True).count(), 2)

    def test_fallo_de_guardado_revierte_ticket_pero_no_reserva(self):
        with patch("apps.tickets.models.TicketQuerySet._establecer_instantanea_inicial", side_effect=RuntimeError("fallo simulado")), \
                self.assertRaisesRegex(RuntimeError, "fallo simulado"):
            self.client.post(self.url, self.datos("Bogotá"))
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 1)
        self.assertTrue(ReservaConsecutivo.objects.get(consecutivo=1).consumida)
        with patch("apps.tickets.views._auto_asignar_tecnico"), patch("apps.tickets.views._sincronizar_ticket_nuevo"), patch("apps.tickets.views.notificar_ticket_creado"):
            self.assertEqual(self.client.post(self.url, self.datos("Medellín")).status_code, 302)
        ticket = Ticket.objects.get()
        self.assertEqual((ticket.codigo, ticket.consecutivo_global), ("DG-ME-0002", 2))

    def test_eliminacion_fisica_no_reutiliza_consecutivo(self):
        with patch("apps.tickets.views._auto_asignar_tecnico"), patch("apps.tickets.views._sincronizar_ticket_nuevo"), patch("apps.tickets.views.notificar_ticket_creado"):
            self.assertEqual(self.client.post(self.url, self.datos("Bogotá")).status_code, 302)
            Ticket.objects.get().delete()
            self.assertEqual(self.client.post(self.url, self.datos("Bogotá")).status_code, 302)
        self.assertEqual(Ticket.objects.get().consecutivo_global, 2)

    def test_no_guarda_si_la_reserva_no_asigna_consecutivo(self):
        from apps.tickets.services.consecutivos import ReservaConsecutivoNoDisponible
        with patch("apps.tickets.services.consecutivos.consumir_reserva_identificada", side_effect=ReservaConsecutivoNoDisponible("reserva inválida")):
            with self.assertRaisesRegex(ReservaConsecutivoNoDisponible, "reserva"):
                self.client.post(self.url, self.datos("Bogotá"))
        self.assertFalse(Ticket.objects.exists())

    def test_sqlite_rechaza_alta_dentro_de_transaccion_externa(self):
        from apps.tickets.services.consecutivos import ReservaConsecutivoNoDisponible

        with transaction.atomic():
            with self.assertRaises(ReservaConsecutivoNoDisponible):
                self.client.post(self.url, self.datos("Bogotá"))
        self.assertFalse(Ticket.objects.exists())

    def test_atomic_requests_restaura_transaccion_despues_de_reservar(self):
        with patch.dict(connection.settings_dict, {"ATOMIC_REQUESTS": True}), \
                patch("apps.tickets.views._auto_asignar_tecnico"), \
                patch("apps.tickets.views._sincronizar_ticket_nuevo", side_effect=RuntimeError("fallo posterior")), \
                self.assertRaisesRegex(RuntimeError, "fallo posterior"):
            self.client.post(self.url, self.datos("Bogotá"))
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 1)
