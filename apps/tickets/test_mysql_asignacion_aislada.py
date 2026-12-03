"""Pruebas reales del motor, exclusivamente en la instancia MySQL aislada."""
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from apps.tickets.models import Categoria, ConfiguracionAutoasignacion, PerfilAutoasignacion, Punto, SecuenciaConsecutivo, Ticket
from apps.tickets.services.autoasignacion_transaccional import asignar_ticket
from apps.tickets.services.consecutivos import crear_ticket_con_reserva


@skipUnless(os.environ.get("DOGGER_MYSQL_AISLADO") == "1" and connection.vendor == "mysql", "Requiere MySQL aislado")
class AsignacionMySQLAisladaTest(TransactionTestCase):
    def setUp(self):
        cfg = connection.settings_dict
        if cfg["HOST"] != "127.0.0.1" or str(cfg["PORT"]) != "13316" or cfg["NAME"] != "test_dogger_aislado":
            raise RuntimeError("Base de pruebas inesperada")
        # En MySQL/Windows Django no incluye el nombre mixto Tickets en flush.
        Ticket.con_eliminados.all().delete()
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})

    def _ticket(self, categoria, prioridad="baja", punto="Norte"):
        ticket = Ticket(titulo="Ficticio", solicitante_nombre="Prueba", solicitante_punto=punto,
                        categoria=categoria, prioridad=prioridad)
        with crear_ticket_con_reserva(ticket):
            pass
        return ticket

    def test_cobertura_preferencia_y_sin_candidatos(self):
        usuarios = get_user_model().objects
        a = usuarios.create_user("a-asignacion@example.invalid", "A", "clave", rol="tecnico")
        b = usuarios.create_user("b-asignacion@example.invalid", "B", "clave", rol="tecnico")
        config = ConfiguracionAutoasignacion.objects.create(pk=1, activa=True)
        categoria = Categoria.objects.create(grupo="Prueba", nombre="Red", tecnico_default=b)
        sin_candidatos = self._ticket(categoria)
        self.assertEqual(asignar_ticket(sin_candidatos.pk).motivo, "sin_candidatos")
        perfil_a = PerfilAutoasignacion.objects.create(tecnico=a, habilitado=True, cobertura_general=True, capacidad=20)
        perfil_b = PerfilAutoasignacion.objects.create(tecnico=b, habilitado=True, cobertura_general=False, capacidad=20)
        punto = Punto.objects.create(nombre="Norte")
        perfil_b.puntos_cobertura.add(punto)
        preferido = self._ticket(categoria)
        decision = asignar_ticket(preferido.pk)
        self.assertEqual((decision.candidato.pk, decision.motivo), (b.pk, "preferencia_categoria"))
        fuera = self._ticket(categoria, punto="Sur")
        self.assertEqual(asignar_ticket(fuera.pk).candidato.pk, a.pk)
        perfil_a.refresh_from_db()
        perfil_a.habilitado = False
        perfil_a.save(update_fields=["habilitado"])
        sin_cobertura = self._ticket(categoria, punto="Sur")
        self.assertEqual(asignar_ticket(sin_cobertura.pk).motivo, "sin_candidatos")
        self.assertIsNone(asignar_ticket(preferido.pk))

    def test_asignaciones_simultaneas_respetan_capacidad(self):
        tecnico = get_user_model().objects.create_user("capacidad@example.invalid", "Tec", "clave", rol="tecnico")
        ConfiguracionAutoasignacion.objects.create(pk=1, activa=True)
        PerfilAutoasignacion.objects.create(tecnico=tecnico, habilitado=True, cobertura_general=True, capacidad=3)
        categoria = Categoria.objects.create(grupo="Prueba", nombre="Capacidad")
        tickets = [self._ticket(categoria, prioridad="alta") for _ in range(2)]
        barrera = threading.Barrier(2)

        def asignar(pk):
            close_old_connections()
            try:
                barrera.wait(timeout=15)
                return asignar_ticket(pk).motivo
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            motivos = list(pool.map(asignar, [ticket.pk for ticket in tickets]))
        self.assertEqual(sorted(motivos), ["capacidad_insuficiente", "menor_ocupacion"])
        self.assertEqual(Ticket.objects.filter(pk__in=[t.pk for t in tickets], tecnico_asignado=tecnico).count(), 1)
