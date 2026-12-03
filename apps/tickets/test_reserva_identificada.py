from uuid import uuid4

from django.db import transaction
from django.test import TransactionTestCase

from apps.tickets.models import ReservaConsecutivo, SecuenciaConsecutivo
from apps.tickets.services.consecutivos import (
    ReservaConsecutivoNoDisponible, consumir_reserva_identificada, crear_reserva_identificada,
)


class ReservaIdentificadaTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.update_or_create(pk=1, defaults={"ultimo": 0})

    def test_consumo_unico_y_rollback_posterior(self):
        operacion = uuid4()
        reserva = crear_reserva_identificada(operacion)
        self.assertEqual(crear_reserva_identificada(operacion).pk, reserva.pk)
        with self.assertRaises(ReservaConsecutivoNoDisponible):
            consumir_reserva_identificada(uuid4(), operacion, reserva.consecutivo)
        consumir_reserva_identificada(reserva.identidad, operacion, reserva.consecutivo)
        with self.assertRaisesRegex(ReservaConsecutivoNoDisponible, "ya consumió"):
            crear_reserva_identificada(operacion)
        with self.assertRaises(RuntimeError), transaction.atomic():
            raise RuntimeError("rollback")
        self.assertTrue(ReservaConsecutivo.objects.get(pk=reserva.pk).consumida)
        with self.assertRaises(ReservaConsecutivoNoDisponible):
            consumir_reserva_identificada(reserva.identidad, operacion, reserva.consecutivo)

    def test_rechaza_consumo_en_transaccion_externa(self):
        reserva = crear_reserva_identificada(uuid4())
        with transaction.atomic(), self.assertRaises(ReservaConsecutivoNoDisponible):
            consumir_reserva_identificada(reserva.identidad, reserva.operacion, reserva.consecutivo)
        reserva.refresh_from_db()
        self.assertFalse(reserva.consumida)
