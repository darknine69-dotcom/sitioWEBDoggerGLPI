from django.db import IntegrityError, transaction
from django.db import connection
from django.test import TransactionTestCase
from django.db.migrations.executor import MigrationExecutor
from django.apps import apps
from django.utils import timezone
from importlib import import_module
from unittest import skipUnless
from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase

from apps.tickets.models import SecuenciaConsecutivo, Ticket
from apps.tickets.services.consecutivos import ReservaConsecutivoNoDisponible, crear_ticket_con_reserva, reservar_consecutivo


@skipUnless(connection.vendor == "sqlite", "Pruebas de reserva y transacciones específicas de SQLite")
class ReservaConsecutivoTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.update_or_create(pk=1, defaults={"ultimo": 0})

    def test_reservas_son_monotonicas_y_sobreviven_al_rollback_posterior(self):
        primero = reservar_consecutivo()
        with self.assertRaisesRegex(RuntimeError, "cancelar"), transaction.atomic():
            raise RuntimeError("cancelar")
        self.assertEqual(reservar_consecutivo(), primero + 1)

    def test_reserva_previa_tickets_prefijos_distintos_y_rollback(self):
        primero = Ticket(titulo="Temporal", solicitante_nombre="Prueba", solicitante_punto="Bogotá")
        segundo = Ticket(titulo="Otro", solicitante_nombre="Prueba", solicitante_punto="Medellín")
        with self.assertRaisesRegex(RuntimeError, "cancelar"):
            with crear_ticket_con_reserva(primero):
                self.assertEqual(primero.codigo, "DG-BO-0001")
                raise RuntimeError("cancelar")
        self.assertFalse(Ticket.con_eliminados.filter(codigo="DG-BO-0001").exists())
        with crear_ticket_con_reserva(segundo):
            self.assertEqual(segundo.codigo, "DG-ME-0002")
        segundo.refresh_from_db()
        self.assertEqual(segundo.consecutivo_global, 2)
        with self.assertRaises(ValueError):
            with crear_ticket_con_reserva(segundo):
                pass

    def test_sqlite_rechaza_reserva_en_transaccion_externa(self):
        with transaction.atomic():
            with self.assertRaises(ReservaConsecutivoNoDisponible):
                reservar_consecutivo()
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 0)

    def test_no_reinicia_si_falta_fila_o_esta_agotada(self):
        SecuenciaConsecutivo.objects.filter(pk=1).delete()
        with self.assertRaises(ReservaConsecutivoNoDisponible):
            reservar_consecutivo()
        SecuenciaConsecutivo.objects.create(pk=1, ultimo=999999)
        with self.assertRaises(ReservaConsecutivoNoDisponible):
            reservar_consecutivo()

    def test_indice_exige_unicidad_solo_para_consecutivos_presentes(self):
        uno = Ticket(titulo="Uno", solicitante_nombre="Prueba")
        dos = Ticket(titulo="Dos", solicitante_nombre="Prueba")
        with crear_ticket_con_reserva(uno):
            pass
        with crear_ticket_con_reserva(dos):
            pass
        tabla = connection.ops.quote_name(Ticket._meta.db_table)
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {tabla} SET consecutivo_global = %s WHERE id = %s", [42, uno.pk])
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(f"UPDATE {tabla} SET consecutivo_global = %s WHERE id = %s", [42, dos.pk])

    def test_inicializacion_considera_eliminados_y_detecta_duplicados(self):
        inicializar = import_module("apps.tickets.migrations.0056_inicializar_secuencia").inicializar
        historico = MigrationExecutor(connection).loader.project_state([("tickets", "0062_reserva_consecutivo")]).apps.get_model("tickets", "Ticket")
        primero = historico._base_manager.create(codigo="DG-BO-0120", titulo="Uno", solicitante_nombre="Prueba")
        Ticket.con_eliminados.filter(pk=primero.pk).update(eliminado_en=timezone.now())
        historico._base_manager.create(codigo="DG-ME-0120", titulo="Dos", solicitante_nombre="Prueba")
        SecuenciaConsecutivo.objects.filter(pk=1).delete()
        with connection.schema_editor() as editor:
            with self.assertRaisesRegex(RuntimeError, "duplicado"):
                inicializar(apps, editor)
        Ticket.con_eliminados.exclude(pk=primero.pk).delete()
        with connection.schema_editor() as editor:
            inicializar(apps, editor)
        self.assertEqual(SecuenciaConsecutivo.objects.get(pk=1).ultimo, 120)


@skipUnless(connection.vendor == "sqlite", "Migración validada aquí solamente en SQLite")
class MigracionSecuenciaTest(TransactionTestCase):
    def test_duplicados_rechazados_antes_de_crear_tabla(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("tickets", "0054_perfil_cuentas_cobertura")])
        try:
            historicos = executor.loader.project_state([("tickets", "0054_perfil_cuentas_cobertura")]).apps
            modelo = historicos.get_model("tickets", "Ticket")
            for codigo in ("DG-BO-0042", "DG-ME-0042"):
                modelo._base_manager.create(codigo=codigo, titulo="Histórico", solicitante_nombre="Prueba")
            with self.assertRaisesRegex(RuntimeError, "duplicado"):
                MigrationExecutor(connection).migrate([("tickets", "0055_secuencia_consecutivo")])
            self.assertNotIn("tickets_secuenciaconsecutivo", connection.introspection.table_names())
        finally:
            modelo._base_manager.filter(codigo__in=["DG-BO-0042", "DG-ME-0042"]).delete()
            MigrationExecutor(connection).migrate([("tickets", "0062_reserva_consecutivo")])

    def test_inicializacion_real_de_migracion_con_historial(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("tickets", "0054_perfil_cuentas_cobertura")])
        try:
            historicos = executor.loader.project_state([("tickets", "0054_perfil_cuentas_cobertura")]).apps
            modelo = historicos.get_model("tickets", "Ticket")
            modelo._base_manager.create(codigo="HD-0050", titulo="Histórico", solicitante_nombre="Prueba")
            executor = MigrationExecutor(connection)
            executor.migrate([("tickets", "0056_inicializar_secuencia")])
            actuales = executor.loader.project_state([("tickets", "0056_inicializar_secuencia")]).apps
            self.assertEqual(actuales.get_model("tickets", "SecuenciaConsecutivo").objects.get(pk=1).ultimo, 50)
            executor = MigrationExecutor(connection)
            executor.migrate([("tickets", "0060_indice_consecutivo_global")])
            actuales = executor.loader.project_state([("tickets", "0060_indice_consecutivo_global")]).apps
            self.assertEqual(actuales.get_model("tickets", "Ticket")._base_manager.get(codigo="HD-0050").consecutivo_global, 50)
        finally:
            MigrationExecutor(connection).migrate([("tickets", "0062_reserva_consecutivo")])


class ReservaMotoresSimuladosTest(SimpleTestCase):
    def test_sqlserver_solicita_numero_nativo(self):
        origen = MagicMock(vendor="microsoft")
        cursor = origen.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (42,)
        with patch("apps.tickets.services.consecutivos.connections") as conexiones:
            conexiones.__getitem__.return_value = origen
            self.assertEqual(reservar_consecutivo(), 42)
        cursor.execute.assert_called_once_with("SELECT NEXT VALUE FOR dbo.dogger_ticket_consecutivo")

    def test_confirma_en_conexion_independiente(self):
        origen = MagicMock(vendor="mysql")
        independiente = origen.copy.return_value
        cursor = independiente.cursor.return_value.__enter__.return_value
        cursor.rowcount = 1
        cursor.fetchone.return_value = (42,)
        with patch("apps.tickets.services.consecutivos.connections") as conexiones:
            conexiones.__getitem__.return_value = origen
            self.assertEqual(reservar_consecutivo(), 42)
        independiente.set_autocommit.assert_called_once_with(False)
        independiente.commit.assert_called_once_with()
        independiente.close.assert_called_once_with()

    def test_falla_cerrado_y_revierte_si_no_hay_fila(self):
        origen = MagicMock(vendor="mysql")
        independiente = origen.copy.return_value
        independiente.cursor.return_value.__enter__.return_value.rowcount = 0
        with patch("apps.tickets.services.consecutivos.connections") as conexiones:
            conexiones.__getitem__.return_value = origen
            with self.assertRaises(ReservaConsecutivoNoDisponible):
                reservar_consecutivo()
        independiente.rollback.assert_called_once_with()
        independiente.commit.assert_not_called()
        independiente.close.assert_called_once_with()
