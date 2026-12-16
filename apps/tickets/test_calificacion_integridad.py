from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TransactionTestCase

from apps.tickets.models import CalificacionTecnico, SecuenciaConsecutivo
from apps.tickets.test_helpers import crear_ticket_prueba


class CalificacionIntegridadTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        usuarios = get_user_model().objects
        self.tecnico = usuarios.create_user("voto-tecnico@example.invalid", "Tec", "clave", rol="tecnico")
        self.usuario = usuarios.create_user("voto-usuario@example.invalid", "Usuario", "clave", rol="usuario")

    def test_general_unica_y_alternancia(self):
        modelo = CalificacionTecnico
        self.assertEqual(modelo.registrar(self.tecnico, self.usuario, 1), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            modelo.objects.create(tecnico=self.tecnico, usuario=self.usuario, valor=-1)
        self.assertEqual(modelo.registrar(self.tecnico, self.usuario, -1), -1)
        self.assertEqual(modelo.registrar(self.tecnico, self.usuario, -1), 0)
        self.assertFalse(modelo.objects.exists())

    def test_por_ticket_es_idempotente_y_separa_voto_general(self):
        ticket = crear_ticket_prueba(titulo="Prueba", solicitante_nombre="Usuario")
        self.assertEqual(CalificacionTecnico.registrar(self.tecnico, self.usuario, 1), 1)
        self.assertEqual(CalificacionTecnico.registrar_ticket_una_vez(self.tecnico, self.usuario, ticket, 1), (1, True))
        self.assertEqual(CalificacionTecnico.registrar_ticket_una_vez(self.tecnico, self.usuario, ticket, -1), (1, False))
        self.assertEqual(CalificacionTecnico.objects.count(), 2)
