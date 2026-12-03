from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.urls import reverse

from apps.tickets.models import SecuenciaConsecutivo
from apps.tickets.test_helpers import crear_ticket_prueba


class EdicionConConsecutivoTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        usuarios = get_user_model().objects
        self.usuario = usuarios.create_user("edicion@example.invalid", "Usuario", "clave", rol="usuario")
        self.otro = usuarios.create_user("ajeno@example.invalid", "Ajeno", "clave", rol="usuario")
        self.ticket = crear_ticket_prueba(titulo="Original", descripcion="Detalle original", solicitante_nombre="Usuario", solicitante_email=self.usuario.email)

    def test_edicion_ajax_preserva_identidad_y_rechaza_ajeno(self):
        url = reverse("tickets:mi_api_editar", args=[self.ticket.pk])
        datos = {"titulo": "Actualizado", "descripcion": "Detalle actualizado"}
        self.client.force_login(self.otro)
        self.assertEqual(self.client.post(url, datos).status_code, 404)
        self.client.force_login(self.usuario)
        identidad = (self.ticket.codigo, self.ticket.consecutivo_global, self.ticket.ans_limite_original)
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.titulo, self.ticket.descripcion), ("Actualizado", "Detalle actualizado"))
        self.assertEqual((self.ticket.codigo, self.ticket.consecutivo_global, self.ticket.ans_limite_original), identidad)

    def test_save_base_no_permite_eludir_identidad_ni_ans(self):
        original = (self.ticket.codigo, self.ticket.consecutivo_global, self.ticket.ans_limite_original)
        self.ticket.codigo = "DG-XX-9999"
        with self.assertRaisesRegex(ValueError, "save_base"):
            self.ticket.save_base()
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.codigo, self.ticket.consecutivo_global, self.ticket.ans_limite_original), original)
        self.ticket.titulo = "Edición legítima"
        self.ticket.save(update_fields=["titulo"])
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.titulo, "Edición legítima")
