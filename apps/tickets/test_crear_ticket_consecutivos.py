from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.urls import resolve, reverse

from apps.tickets.models import SecuenciaConsecutivo, Ticket
from apps.tickets.forms import TicketForm
from apps.tickets.services.consecutivos import ReservaConsecutivoNoDisponible


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}, DOGGER_FONDO_ASINCRONO=False, DOGGER_FONDO_DURABLE=False)
class CrearTicketConsecutivosTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.update_or_create(pk=1, defaults={"ultimo": 0})
        self.url = reverse("tickets:crear_ticket")

    def datos(self, punto):
        return {"titulo": "Falla de impresora", "descripcion": "La impresora no responde", "solicitante_nombre": "Prueba", "solicitante_email": "prueba@example.test", "solicitante_punto": punto}

    def test_altas_de_tres_roles_reservan_sin_recorrer_historial(self):
        with patch("apps.tickets.models.TicketQuerySet.iterator", side_effect=AssertionError("Recorrido anterior")), \
                patch("apps.tickets.views._auto_asignar_tecnico"), patch("apps.tickets.views._sincronizar_ticket_nuevo"), patch("apps.tickets.views.notificar_ticket_creado"):
            for rol, punto in (("usuario", "Bogotá"), ("tecnico", "Medellín"), ("admin", "Cali")):
                usuario = get_user_model().objects.create_user(f"{rol}@example.test", rol, "x", rol=rol)
                self.client.force_login(usuario)
                self.assertEqual(self.client.post(self.url, self.datos(punto)).status_code, 302)
        self.assertEqual(set(Ticket.objects.values_list("codigo", "consecutivo_global")), {("DG-BO-0001", 1), ("DG-ME-0002", 2), ("DG-CA-0003", 3)})
        self.assertIn("default", resolve(self.url).func._non_atomic_requests)

    def test_rollback_del_alta_no_revierte_la_reserva(self):
        usuario = get_user_model().objects.create_user("tec@example.test", "Tec", "x", rol="tecnico")
        self.client.force_login(usuario)
        with patch("apps.tickets.models.TicketQuerySet._establecer_instantanea_inicial", side_effect=RuntimeError("fallo simulado")), self.assertRaisesRegex(RuntimeError, "fallo simulado"):
            self.client.post(self.url, self.datos("Bogotá"))
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 1)

    def test_transaccion_externa_sqlite_se_rechaza(self):
        usuario = get_user_model().objects.create_user("tec@example.test", "Tec", "x", rol="tecnico")
        self.client.force_login(usuario)
        with transaction.atomic():
            with self.assertRaises(ReservaConsecutivoNoDisponible):
                self.client.post(self.url, self.datos("Bogotá"))
        self.assertFalse(Ticket.objects.exists())

    def test_portal_y_formulario_comparten_consecutivo(self):
        with patch("apps.tickets.models.TicketQuerySet.iterator", side_effect=AssertionError("Recorrido anterior")), \
                patch("apps.tickets.views._auto_asignar_tecnico"), patch("apps.tickets.views._sincronizar_ticket_nuevo"), patch("apps.tickets.views.notificar_ticket_creado"):
            self.assertEqual(self.client.post(reverse("tickets:portal"), self.datos("Bogotá")).status_code, 302)
            usuario = get_user_model().objects.create_user("tec@example.test", "Tec", "x", rol="tecnico")
            self.client.force_login(usuario)
            self.assertEqual(self.client.post(self.url, self.datos("Medellín")).status_code, 302)
        self.assertEqual(set(Ticket.objects.values_list("codigo", "consecutivo_global")), {("DG-BO-0001", 1), ("DG-ME-0002", 2)})

    def test_formulario_con_commit_reserva_antes_de_guardar(self):
        formulario = TicketForm(data=self.datos("Bogotá"))
        self.assertTrue(formulario.is_valid(), formulario.errors)
        with patch("apps.tickets.models.TicketQuerySet.iterator", side_effect=AssertionError("Recorrido anterior")):
            ticket = formulario.save()
        ticket.refresh_from_db()
        self.assertEqual((ticket.codigo, ticket.consecutivo_global), ("DG-BO-0001", 1))

    def test_atomic_requests_revierte_negocio_y_conserva_reserva(self):
        usuario = get_user_model().objects.create_user("tec@example.test", "Tec", "x", rol="tecnico")
        self.client.force_login(usuario)
        with patch.dict(connection.settings_dict, {"ATOMIC_REQUESTS": True}), \
                patch("apps.tickets.views._auto_asignar_tecnico"), \
                patch("apps.tickets.views._sincronizar_ticket_nuevo", side_effect=RuntimeError("fallo posterior")), \
                self.assertRaisesRegex(RuntimeError, "fallo posterior"):
            self.client.post(self.url, self.datos("Bogotá"))
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 1)

    def test_altas_de_distintos_flujos_comparten_contador(self):
        from apps.tickets.services.transiciones_ans import crear_tickets_ans

        with patch("apps.tickets.models.TicketQuerySet.iterator", side_effect=AssertionError("Recorrido anterior")), \
                patch("apps.tickets.views._auto_asignar_tecnico"), patch("apps.tickets.views._sincronizar_ticket_nuevo"), patch("apps.tickets.views.notificar_ticket_creado"):
            self.assertEqual(self.client.post(reverse("tickets:portal"), self.datos("Bogotá")).status_code, 302)
            usuario = get_user_model().objects.create_user("punto@example.test", "Punto", "x", rol="usuario")
            self.client.force_login(usuario)
            self.assertEqual(self.client.post(reverse("tickets:mi_panel"), self.datos("Medellín")).status_code, 302)
            formulario = TicketForm(data=self.datos("Cali"))
            self.assertTrue(formulario.is_valid(), formulario.errors)
            formulario.save()
            crear_tickets_ans([Ticket(titulo="Lote", solicitante_nombre="Prueba", solicitante_punto="Pereira")])
        self.assertEqual(set(Ticket.objects.values_list("codigo", "consecutivo_global")), {("DG-BO-0001", 1), ("DG-ME-0002", 2), ("DG-CA-0003", 3), ("DG-PE-0004", 4)})
