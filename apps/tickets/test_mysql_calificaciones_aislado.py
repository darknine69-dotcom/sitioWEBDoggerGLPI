import os
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import IntegrityError, close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase

from apps.tickets.models import CalificacionTecnico, SecuenciaConsecutivo
from apps.tickets.test_helpers import crear_ticket_prueba


@skipUnless(os.getenv("DOGGER_MYSQL_AISLADO") == "1" and connection.vendor == "mysql", "Requiere MySQL aislado")
class CalificacionesConcurrentesMySQLTest(TransactionTestCase):
    def test_alternancia_y_ticket_con_conexiones_independientes(self):
        cfg = connection.settings_dict
        if cfg["HOST"] != "127.0.0.1" or str(cfg["PORT"]) != "13316" or cfg["NAME"] != "test_dogger_aislado":
            raise RuntimeError("Base de pruebas inesperada")
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        usuarios = get_user_model().objects
        tecnico = usuarios.create_user("concurrente-tecnico@example.invalid", "Tec", "clave", rol="tecnico")
        usuario = usuarios.create_user("concurrente-usuario@example.invalid", "Usuario", "clave", rol="usuario")
        ticket = crear_ticket_prueba(titulo="Concurrencia", solicitante_nombre="Usuario")

        def ejecutar(ticket_id):
            barrera = threading.Barrier(2)

            def votar(_):
                close_old_connections()
                try:
                    u = get_user_model().objects.get(pk=usuario.pk)
                    t = get_user_model().objects.get(pk=tecnico.pk)
                    barrera.wait(timeout=15)
                    if ticket_id:
                        from apps.tickets.models import Ticket
                        return CalificacionTecnico.registrar_ticket_una_vez(t, u, Ticket.objects.get(pk=ticket_id), 1)
                    return CalificacionTecnico.registrar(t, u, 1)
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(votar, range(2)))

        self.assertEqual(sorted(ejecutar(None)), [0, 1])
        self.assertEqual(CalificacionTecnico.objects.filter(ticket__isnull=True).count(), 0)
        resultados = ejecutar(ticket.pk)
        self.assertEqual(sorted(resultados), [(1, False), (1, True)])
        self.assertEqual(CalificacionTecnico.objects.filter(ticket=ticket).count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CalificacionTecnico.objects.create(tecnico=tecnico, usuario=usuario, ticket=ticket, valor=-1)
        CalificacionTecnico.objects.create(tecnico=tecnico, usuario=usuario, valor=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CalificacionTecnico.objects.create(tecnico=tecnico, usuario=usuario, valor=-1)
