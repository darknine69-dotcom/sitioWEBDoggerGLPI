"""Valida índices físicos en una instancia MySQL aislada y explícita."""
import os
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.test import TransactionTestCase

from apps.tickets.models import ElementoMiLista, Punto


@skipUnless(os.environ.get("DOGGER_MYSQL_AISLADO") == "1" and connection.vendor == "mysql", "Requiere MySQL aislado")
class UnicidadMiListaMySQLTest(TransactionTestCase):
    def setUp(self):
        cfg = connection.settings_dict
        if cfg["HOST"] != "127.0.0.1" or str(cfg["PORT"]) != "13316" or cfg["NAME"] != "test_dogger_aislado":
            raise RuntimeError("Base de pruebas inesperada")

    def test_indice_por_usuario_punto_y_correo_y_vacios(self):
        usuarios = get_user_model().objects
        observador = usuarios.create_user("obs-lista@example.invalid", "Obs", "x", rol="observador")
        usuario = usuarios.create_user("usuario-lista@example.invalid", "Usuario", "x", rol="usuario")
        otro = usuarios.create_user("usuario-otro@example.invalid", "Otro", "x", rol="usuario")
        punto = Punto.objects.create(nombre="Punto ficticio")
        ElementoMiLista.objects.create(observador=observador, usuario=usuario, usuario_email="persona@example.invalid", punto=punto)
        for valores in ({"usuario": usuario}, {"punto": punto}, {"usuario_email": "persona@example.invalid"}):
            with self.subTest(valores=valores), self.assertRaises(IntegrityError), transaction.atomic():
                ElementoMiLista.objects.create(observador=observador, **valores)
        ElementoMiLista.objects.create(observador=observador, usuario=otro, usuario_email="")
        ElementoMiLista.objects.create(observador=observador, usuario_email="")

    def test_reparacion_0063_repetible_tras_indice_ausente(self):
        from importlib import import_module
        from django.apps import apps

        migracion = import_module("apps.tickets.migrations.0063_reparar_columna_calificacion")
        tabla = "CalificacionesTecnicos"
        with connection.cursor() as cursor:
            cursor.execute("CREATE INDEX `ix_prueba_tecnico` ON `CalificacionesTecnicos` (`tecnico_id`)")
            cursor.execute("ALTER TABLE `CalificacionesTecnicos` DROP INDEX `uq_calificacion_tecnico_usuario_ticket`")
        for _ in range(2):
            with connection.schema_editor() as editor:
                migracion.asegurar_columna(apps, editor)
        with connection.cursor() as cursor:
            columnas = [c.name.lower() for c in connection.introspection.get_table_description(cursor, tabla)]
            indices = connection.introspection.get_constraints(cursor, tabla)
        self.assertEqual(columnas.count("ticket_id"), 1)
        self.assertTrue(indices["uq_calificacion_tecnico_usuario_ticket"]["unique"])
        self.assertNotIn("uq_calificacion_tecnico_usuario", indices)
