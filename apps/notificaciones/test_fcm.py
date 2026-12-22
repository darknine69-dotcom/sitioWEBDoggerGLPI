import json
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from apps.notificaciones.models import DispositivoFCM, Notificacion

class FCMTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.a = U.objects.create_user(email='fcm-a@example.org', nombre='A', rol='usuario', password='pass')
        self.b = U.objects.create_user(email='fcm-b@example.org', nombre='B', rol='usuario', password='pass')
        self.url = reverse('android_dispositivo')
        self.token = 'fcm_test_' + 'a'*100

    def post(self, **datos):
        return self.client.post(self.url, json.dumps({'token':self.token, **datos}), content_type='application/json')

    def test_registro_privado_y_rechazo_transferencia(self):
        self.client.force_login(self.a)
        self.assertEqual(self.post(user=self.b.pk).status_code, 200)
        self.assertEqual(DispositivoFCM.objects.get().usuario, self.a)
        self.client.force_login(self.b)
        self.assertEqual(self.post().status_code, 409)
        self.assertEqual(DispositivoFCM.objects.get().usuario, self.a)

    def test_apertura_solo_propietario(self):
        n = Notificacion.objects.create(usuario=self.a, tipo='sistema', titulo='Prueba', mensaje='Mensaje', url='/')
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse('android_abrir', args=[n.pk])).status_code, 404)
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse('android_abrir', args=[n.pk])).status_code, 302)
        n.refresh_from_db(); self.assertTrue(n.leida)

    def test_baja_pertenece_a_la_cuenta(self):
        self.client.force_login(self.a); self.post()
        self.client.force_login(self.b); self.post(accion='baja')
        self.assertTrue(DispositivoFCM.objects.get().activo)
        self.client.force_login(self.a); self.post(accion='baja')
        self.assertFalse(DispositivoFCM.objects.get().activo)

    @patch("apps.notificaciones.fcm.configuracion", return_value=object())
    @patch("firebase_admin.messaging.send")
    def test_envio_despues_de_registro_y_sin_repetir(self, send, config):
        from apps.notificaciones.fcm import procesar
        self.client.force_login(self.a)
        self.post()
        aviso = Notificacion.objects.create(usuario=self.a, tipo="sistema", titulo="Nuevo", mensaje="Detalle")
        self.assertEqual(procesar(), (1, 0))
        self.assertEqual(procesar(), (0, 0))
        self.assertEqual(send.call_count, 1)
        self.assertEqual(DispositivoFCM.objects.get().ultimo_aviso, aviso.pk)

    def test_cerrar_sesion_desvincula_y_permita_cambio_de_cuenta(self):
        self.client.force_login(self.a)
        self.post()
        self.client.post(reverse('accounts:logout'))
        self.assertFalse(DispositivoFCM.objects.get().activo)
        self.client.force_login(self.b)
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(DispositivoFCM.objects.get().usuario, self.b)

    @patch("apps.notificaciones.fcm.configuracion", return_value=object())
    @patch("firebase_admin.messaging.send", side_effect=RuntimeError("temporal"))
    def test_fallo_temporal_reintenta_sin_perder_aviso(self, send, config):
        from apps.notificaciones.fcm import procesar
        self.client.force_login(self.a); self.post()
        cursor_inicial = DispositivoFCM.objects.get().ultimo_aviso
        Notificacion.objects.create(usuario=self.a, tipo="sistema", titulo="Nuevo", mensaje="Detalle")
        self.assertEqual(procesar(), (0, 1))
        dispositivo = DispositivoFCM.objects.get()
        self.assertEqual(dispositivo.ultimo_aviso, cursor_inicial)
        self.assertEqual(dispositivo.fallos, 1)
        self.assertTrue(dispositivo.activo)
        self.assertEqual(procesar(), (0, 0))

    @patch("apps.notificaciones.fcm.configuracion", return_value=object())
    def test_token_no_registrado_se_desactiva(self, config):
        from firebase_admin import messaging
        from apps.notificaciones.fcm import procesar
        self.client.force_login(self.a); self.post()
        Notificacion.objects.create(usuario=self.a, tipo="sistema", titulo="Nuevo", mensaje="Detalle")
        with patch("firebase_admin.messaging.send", side_effect=messaging.UnregisteredError("invalid")):
            self.assertEqual(procesar(), (0, 1))
        self.assertFalse(DispositivoFCM.objects.get().activo)

    def test_renovar_token_desactiva_anterior_y_preserva_cursor(self):
        self.client.force_login(self.a)
        instalacion = 'device-1234567890-abcdef'
        self.post(instalacion=instalacion)
        anterior = DispositivoFCM.objects.get()
        anterior.ultimo_aviso = 73; anterior.save(update_fields=['ultimo_aviso'])
        self.token = 'nuevo-token-' + 'b'*100
        self.assertEqual(self.post(instalacion=instalacion).status_code, 200)
        anterior.refresh_from_db()
        self.assertFalse(anterior.activo)
        nuevo = DispositivoFCM.objects.get(activo=True)
        self.assertEqual(nuevo.ultimo_aviso, 73)

    @patch("apps.notificaciones.fcm.configuracion", return_value=object())
    @patch("firebase_admin.messaging.send")
    def test_sesion_invalidada_desactiva_dispositivo_sin_enviar(self, send, config):
        from apps.notificaciones.fcm import procesar
        from django.contrib.sessions.models import Session
        self.client.force_login(self.a); self.post()
        Notificacion.objects.create(usuario=self.a, tipo="sistema", titulo="Nuevo", mensaje="Detalle")
        Session.objects.filter(session_key=self.client.session.session_key).delete()
        self.assertEqual(procesar(), (0, 0))
        self.assertFalse(DispositivoFCM.objects.get().activo)
        send.assert_not_called()

    def test_registro_requiere_csrf(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.a)
        respuesta = cliente.post(self.url, json.dumps({'token': self.token}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(DispositivoFCM.objects.exists())

    def test_vinculo_coincide_con_sesion_autenticada(self):
        import hashlib
        self.client.force_login(self.a)
        respuesta = self.post()
        esperado = hashlib.sha256(self.client.session.session_key.encode()).hexdigest()
        self.assertEqual(respuesta.json()['vinculo'], esperado)

    def test_abrir_aviso_no_permite_redireccion_externa(self):
        aviso = Notificacion.objects.create(usuario=self.a, tipo='sistema', titulo='Aviso', mensaje='Detalle', url='https://externo.example/')
        self.client.force_login(self.a)
        respuesta = self.client.get(reverse('android_abrir', args=[aviso.pk]))
        self.assertEqual(respuesta.url, reverse('notificaciones:centro'))

    def test_monitoreo_reservado_a_administradores_y_sin_token(self):
        self.client.force_login(self.a)
        self.post()
        self.assertEqual(self.client.get(reverse('fcm_monitoreo')).status_code, 404)
        admin = get_user_model().objects.create_user(email='fcm-admin@example.org', nombre='Admin', rol='admin', password='pass')
        self.client.force_login(admin)
        respuesta = self.client.get(reverse('fcm_monitoreo'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, self.token)

    @patch("apps.notificaciones.fcm.configuracion", return_value=object())
    @patch("firebase_admin.messaging.send")
    def test_registra_apertura_del_enlace_de_aviso_autorizado(self, send, config):
        from apps.notificaciones.fcm import procesar
        from apps.notificaciones.models import OperacionFCM
        self.client.force_login(self.a)
        self.post()
        aviso = Notificacion.objects.create(usuario=self.a, tipo='sistema', titulo='Nuevo', mensaje='Detalle')
        procesar()
        operacion = OperacionFCM.objects.get(resultado='aceptado')
        self.assertIsNone(operacion.abierto_en)
        self.client.get(reverse('android_abrir', args=[aviso.pk]))
        operacion.refresh_from_db()
        self.assertIsNotNone(operacion.abierto_en)

    @patch("apps.notificaciones.fcm.configuracion", return_value=object())
    @patch("firebase_admin.messaging.send")
    def test_multiples_avisos_se_procesan_en_orden_sin_saltos(self, send, config):
        from apps.notificaciones.fcm import procesar
        self.client.force_login(self.a)
        self.post()
        primero = Notificacion.objects.create(usuario=self.a, tipo='sistema', titulo='Uno', mensaje='Detalle')
        segundo = Notificacion.objects.create(usuario=self.a, tipo='sistema', titulo='Dos', mensaje='Detalle')
        self.assertEqual(procesar(), (1, 0))
        self.assertEqual(DispositivoFCM.objects.get().ultimo_aviso, primero.pk)
        self.assertEqual(procesar(), (1, 0))
        self.assertEqual(DispositivoFCM.objects.get().ultimo_aviso, segundo.pk)
        self.assertEqual(send.call_count, 2)
