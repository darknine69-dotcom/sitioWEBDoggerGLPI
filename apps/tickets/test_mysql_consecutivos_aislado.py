"""Concurrencia real optativa; exige una base de pruebas local explícita."""
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless

from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from apps.tickets.models import SecuenciaConsecutivo, Ticket
from apps.tickets.services.consecutivos import crear_ticket_con_reserva


@skipUnless(os.environ.get("DOGGER_MYSQL_AISLADO") == "1" and connection.vendor == "mysql",
            "Requiere MySQL aislado habilitado expresamente")
class ConcurrenciaMySQLAisladaTest(TransactionTestCase):
    def setUp(self):
        configuracion = connection.settings_dict
        if configuracion["HOST"] != "127.0.0.1" or str(configuracion["PORT"]) != "13316" or configuracion["NAME"] != "test_dogger_aislado":
            raise RuntimeError("Solo se permite la base MySQL local de pruebas aislada")
        # El flush de Django omite el nombre mixto Tickets en MySQL/Windows.
        Ticket.con_eliminados.all().delete()
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})

    def test_creaciones_concurrentes(self):
        barrera = None

        def crear(indice):
            close_old_connections()
            try:
                ticket = Ticket(titulo=f"Prueba {indice}", solicitante_nombre="Prueba", solicitante_punto="Bogotá" if indice % 2 else "Medellín")
                barrera.wait(timeout=30)
                with crear_ticket_con_reserva(ticket):
                    return ticket.consecutivo_global, ticket.codigo
            finally:
                connections.close_all()

        for cantidad in (10, 50, 100):
            with self.subTest(cantidad=cantidad):
                barrera = threading.Barrier(cantidad)
                with ThreadPoolExecutor(max_workers=cantidad) as ejecutor:
                    resultados = list(ejecutor.map(crear, range(cantidad)))
                self.assertEqual(len({numero for numero, _ in resultados}), cantidad)
                self.assertEqual(len({codigo for _, codigo in resultados}), cantidad)
        self.assertEqual(Ticket.objects.count(), 160)
        self.assertEqual(Ticket.objects.values("consecutivo_global").distinct().count(), 160)

    def test_rollback_y_eliminacion_no_reutilizan(self):
        temporal = Ticket(titulo="Rollback", solicitante_nombre="Prueba")
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with crear_ticket_con_reserva(temporal):
                primero = temporal.consecutivo_global
                raise RuntimeError("rollback")
        segundo = Ticket(titulo="Eliminar", solicitante_nombre="Prueba")
        with crear_ticket_con_reserva(segundo):
            pass
        self.assertGreater(segundo.consecutivo_global, primero)
        numero_eliminado = segundo.consecutivo_global
        segundo.delete()
        nuevo = Ticket(titulo="Posterior", solicitante_nombre="Prueba")
        with crear_ticket_con_reserva(nuevo):
            pass
        self.assertGreater(nuevo.consecutivo_global, numero_eliminado)

    def test_autoasignacion_real_con_bloqueo(self):
        from django.contrib.auth import get_user_model
        from apps.tickets.models import Categoria, ConfiguracionAutoasignacion, PerfilAutoasignacion
        from apps.tickets.services.autoasignacion_transaccional import asignar_ticket

        self.assertTrue(connection.features.has_select_for_update)
        categoria = Categoria.objects.create(grupo="Prueba", nombre="Red")
        tecnico = get_user_model().objects.create_user("mysql-tecnico@example.invalid", "Técnico", "clave", rol="tecnico")
        ConfiguracionAutoasignacion.objects.update_or_create(pk=1, defaults={"activa": True})
        PerfilAutoasignacion.objects.create(tecnico=tecnico, habilitado=True, cobertura_general=True, capacidad=10)
        ticket = Ticket(titulo="Asignación", categoria=categoria, prioridad="alta", solicitante_nombre="Prueba")
        with crear_ticket_con_reserva(ticket):
            pass
        decision = asignar_ticket(ticket.pk)
        ticket.refresh_from_db()
        self.assertEqual(ticket.tecnico_asignado_id, tecnico.pk)
        self.assertEqual(decision.candidato.pk, tecnico.pk)
