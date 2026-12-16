import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.mail import send_mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.accounts.models import ResetPasswordToken, Usuario
from apps.tickets.models import SecuenciaConsecutivo, TareaDiferida, Ticket
from apps.tickets.services.consecutivos import crear_ticket_con_reserva
from apps.tickets.test_helpers import crear_ticket_prueba
from apps.tickets.services.cola_durable import encolar, procesar_una
from apps.tickets.services.fondo import en_fondo
from apps.tickets.services.glpi_client import sync_followup_to_glpi


class ColaDurableTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})

    def test_lote_real_procesa_dos_correos_una_sola_vez(self):
        primera, segunda = self._correo(), self._correo()
        with patch("apps.tickets.services.cola_durable.send_mail", return_value=1) as enviar:
            call_command("procesar_tareas", max_tareas=5, stdout=StringIO())
            call_command("procesar_tareas", max_tareas=5, stdout=StringIO())
        primera.refresh_from_db()
        segunda.refresh_from_db()
        self.assertEqual(enviar.call_count, 2)
        self.assertEqual(primera.estado, TareaDiferida.Estado.COMPLETADA)
        self.assertEqual(segunda.estado, TareaDiferida.Estado.COMPLETADA)
        self.assertEqual((primera.intentos, segunda.intentos), (1, 1))
        self.assertEqual((primera.datos, segunda.datos), ("", ""))

    def test_lote_no_reenvia_resultado_incierto_y_continua(self):
        primera, segunda = self._correo(), self._correo()
        with patch("apps.tickets.services.cola_durable.send_mail", side_effect=[TimeoutError(), 1]) as enviar:
            with self.assertLogs("apps.tickets.services.cola_durable", level="ERROR"):
                call_command("procesar_tareas", max_tareas=5, stdout=StringIO())
            call_command("procesar_tareas", max_tareas=5, stdout=StringIO())
        primera.refresh_from_db()
        segunda.refresh_from_db()
        self.assertEqual(enviar.call_count, 2)
        self.assertEqual(primera.estado, TareaDiferida.Estado.REVISAR)
        self.assertEqual(segunda.estado, TareaDiferida.Estado.COMPLETADA)
        self.assertEqual((primera.intentos, segunda.intentos), (1, 1))

    def test_estado_agrupa_conteos_sin_revelar_datos(self):
        tarea = self._correo()
        TareaDiferida.objects.filter(pk=tarea.pk).update(estado=TareaDiferida.Estado.REVISAR)
        from apps.tickets.services.cola_durable import tareas_estancadas
        with self.assertNumQueries(6):
            anterior = {estado: TareaDiferida.objects.filter(estado=estado).count()
                        for estado, _ in TareaDiferida.Estado.choices}
            estancadas = tareas_estancadas().count()
        salida = StringIO()
        with self.assertNumQueries(2):
            call_command("procesar_tareas", estado=True, stdout=salida)
        for estado, etiqueta in TareaDiferida.Estado.choices:
            self.assertIn(f"{etiqueta}: {anterior[estado]}", salida.getvalue())
        self.assertIn(f"Reservadas hace más de 10 min: {estancadas}", salida.getvalue())
        self.assertNotIn("codigo-secreto-123", salida.getvalue())

    @override_settings(DOGGER_FONDO_ASINCRONO=True, DOGGER_FONDO_DURABLE=True, DEFAULT_FROM_EMAIL="origen@example.invalid")
    def test_ticket_creado_registra_dos_correos_sin_enviar(self):
        from apps.tickets.notifications import notificar_ticket_creado

        tecnico = Usuario.objects.create_user(email="tecnico@example.invalid", password="x", nombre="Técnico", rol=Usuario.Rol.TECNICO)
        ticket = crear_ticket_prueba(titulo="Caso", descripcion="Prueba", solicitante_nombre="Persona",
                                       solicitante_email="persona@example.invalid", tecnico_asignado=tecnico)
        with patch("apps.tickets.services.fondo.en_pruebas", return_value=False), patch("django.core.mail.backends.locmem.EmailBackend.send_messages") as enviar:
            notificar_ticket_creado(ticket)
            self.assertEqual(TareaDiferida.objects.filter(tipo="correo", estado=TareaDiferida.Estado.PENDIENTE).count(), 2)
            enviar.assert_not_called()

    @override_settings(DOGGER_FONDO_ASINCRONO=True, DOGGER_FONDO_DURABLE=True, DEFAULT_FROM_EMAIL="origen@example.invalid")
    def test_ticket_y_correos_se_revierten_juntos(self):
        from apps.tickets.notifications import notificar_ticket_creado

        with patch("apps.tickets.services.fondo.en_pruebas", return_value=False):
            with self.assertRaisesRegex(ValueError, "provocar rollback"):
                ticket = Ticket(titulo="Caso rollback", descripcion="Prueba", solicitante_nombre="Persona", solicitante_email="persona@example.invalid")
                with crear_ticket_con_reserva(ticket):
                    notificar_ticket_creado(ticket)
                    self.assertTrue(TareaDiferida.objects.filter(tipo="correo").exists())
                    raise ValueError("provocar rollback")
        self.assertFalse(Ticket.objects.filter(titulo="Caso rollback").exists())
        self.assertFalse(TareaDiferida.objects.filter(tipo="correo").exists())

    def _correo(self):
        return encolar(send_mail, ("Asunto", "codigo-secreto-123", "origen@example.test", ["destino@example.test"]), {"html_message": "<p>Hola</p>"})

    def test_datos_en_bd_estan_cifrados_y_se_borran_tras_entrega(self):
        tarea = self._correo()
        with connection.cursor() as cursor:
            cursor.execute("SELECT datos FROM " + connection.ops.quote_name(TareaDiferida._meta.db_table) + " WHERE id = %s", [tarea.pk])
            datos_guardados = cursor.fetchone()[0]
        self.assertNotIn("codigo-secreto-123", datos_guardados)
        with patch("apps.tickets.services.cola_durable.send_mail", return_value=1) as enviar:
            self.assertEqual(procesar_una(), tarea.pk)
        self.assertFalse(enviar.call_args.kwargs["fail_silently"])
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, TareaDiferida.Estado.COMPLETADA)
        self.assertEqual(tarea.datos, "")
        self.assertIsNone(procesar_una())
        self.assertEqual(enviar.call_count, 1)

    def test_error_no_se_repite_automaticamente_y_requiere_confirmacion(self):
        tarea = self._correo()
        with patch("apps.tickets.services.cola_durable.send_mail", side_effect=OSError("detalle privado")), self.assertLogs("apps.tickets.services.cola_durable", level="ERROR") as logs:
            procesar_una()
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, TareaDiferida.Estado.REVISAR)
        self.assertEqual(tarea.ultimo_error, "OSError")
        self.assertNotIn("detalle privado", " ".join(logs.output))
        self.assertIsNone(procesar_una())
        with self.assertRaises(CommandError):
            call_command("procesar_tareas", reintentar=tarea.pk, stdout=StringIO())
        call_command("procesar_tareas", reintentar=tarea.pk, confirmar=True, stdout=StringIO())
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, TareaDiferida.Estado.PENDIENTE)

    def test_encolado_participa_en_la_transaccion(self):
        try:
            with transaction.atomic():
                self._correo()
                raise ValueError("rollback")
        except ValueError:
            pass
        self.assertFalse(TareaDiferida.objects.exists())

    def test_no_se_permiten_funciones_arbitrarias(self):
        with self.assertRaises(ValueError):
            encolar(lambda: None, (), {})
        self.assertFalse(TareaDiferida.objects.exists())

    @override_settings(DOGGER_FONDO_ASINCRONO=True, DOGGER_FONDO_DURABLE=True)
    def test_modo_durable_no_crea_un_hilo(self):
        with patch("apps.tickets.services.fondo.en_pruebas", return_value=False):
            tarea = en_fondo(send_mail, "Asunto", "Texto", "de@example.test", ["para@example.test"])
        self.assertEqual(tarea.estado, TareaDiferida.Estado.PENDIENTE)
        self.assertEqual(json.loads(tarea.datos)["texto"], "Texto")

    def test_seguimiento_glpi_usa_ticket_existente(self):
        ticket = crear_ticket_prueba(titulo="Caso", descripcion="Detalle", solicitante_nombre="A", solicitante_email="a@example.test")
        tarea = encolar(sync_followup_to_glpi, (ticket, "Seguimiento"), {})
        with patch("apps.tickets.services.cola_durable.sync_followup_to_glpi", return_value=True) as enviar:
            procesar_una()
        self.assertEqual(enviar.call_args.args[0].pk, ticket.pk)
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, TareaDiferida.Estado.COMPLETADA)

    def test_reserva_abandonada_exige_revision_explicita(self):
        tarea = self._correo()
        TareaDiferida.objects.filter(pk=tarea.pk).update(estado=TareaDiferida.Estado.PROCESANDO, reservado_en=timezone.now() - timedelta(minutes=11))
        with self.assertRaises(CommandError):
            call_command("procesar_tareas", marcar_estancada=tarea.pk, stdout=StringIO())
        call_command("procesar_tareas", marcar_estancada=tarea.pk, confirmar=True, stdout=StringIO())
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, TareaDiferida.Estado.REVISAR)
        self.assertIsNone(procesar_una())

    def test_codigo_reset_vencido_o_reemplazado_no_se_envia(self):
        usuario = Usuario.objects.create_user(email="reset@example.test", password="secreta", nombre="Prueba", rol=Usuario.Rol.USUARIO)
        for modo in ("vencido", "reemplazado", "usado"):
            with self.subTest(modo=modo):
                token = ResetPasswordToken.generar(usuario)
                tarea = encolar(send_mail, ("Reset", token.codigo, "de@example.test", [usuario.email]), {}, reset_token_id=token.pk)
                if modo == "vencido":
                    ResetPasswordToken.objects.filter(pk=token.pk).update(creado=timezone.now() - timedelta(minutes=31))
                elif modo == "reemplazado":
                    ResetPasswordToken.generar(usuario)
                else:
                    ResetPasswordToken.objects.filter(pk=token.pk).update(usado=True)
                with patch("apps.tickets.services.cola_durable.send_mail") as enviar:
                    procesar_una()
                    enviar.assert_not_called()
                tarea.refresh_from_db()
                self.assertEqual(tarea.estado, TareaDiferida.Estado.FALLIDA)
                self.assertEqual(tarea.datos, "")
                with self.assertRaises(CommandError):
                    call_command("procesar_tareas", reintentar=tarea.pk, confirmar=True, stdout=StringIO())

    def test_codigo_reset_vigente_se_envia(self):
        usuario = Usuario.objects.create_user(email="reset@example.test", password="secreta", nombre="Prueba", rol=Usuario.Rol.USUARIO)
        token = ResetPasswordToken.generar(usuario)
        tarea = encolar(send_mail, ("Reset", token.codigo, "de@example.test", [usuario.email]), {}, reset_token_id=token.pk)
        with patch("apps.tickets.services.cola_durable.send_mail", return_value=1) as enviar:
            procesar_una()
        enviar.assert_called_once()
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, TareaDiferida.Estado.COMPLETADA)
