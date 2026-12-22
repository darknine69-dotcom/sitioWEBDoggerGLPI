import base64
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from requests import Response

from apps.accounts.models import Usuario
from .models import Notificacion, SuscripcionPush
from .push import configuracion, procesar


@override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class PushTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "test.pem"
        key = ec.generate_private_key(ec.SECP256R1())
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                         serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        env = patch.dict(os.environ, DOGGER_VAPID_KEY_FILE=str(path),
                         DOGGER_VAPID_CONTACT="mailto:test@example.org")
        env.start()
        self.addCleanup(env.stop)
        self.user = Usuario.objects.create_user(email="test@example.org", nombre="Test", rol="usuario")
        self.client.force_login(self.user)
        self.url = reverse("notificaciones:push")
        self.data = {"endpoint": "https://fcm.googleapis.com/fcm/send/test",
                     "keys": {"p256dh": configuracion()[2],
                              "auth": base64.urlsafe_b64encode(os.urandom(16)).decode()}}

    def post(self, accion):
        return self.client.post(self.url, json.dumps({"accion": accion, "datos": self.data}),
                                content_type="application/json")

    def test_privacidad(self):
        self.assertEqual(Client().post(self.url).status_code, 302)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url).status_code, 403)
        self.assertEqual(self.post("alta").status_code, 200)
        otro = Usuario.objects.create_user(email="otro@example.org", nombre="Otro", rol="usuario")
        self.client.force_login(otro)
        self.assertEqual(self.post("alta").status_code, 409)
        self.post("baja")
        self.assertEqual(SuscripcionPush.objects.get().usuario, self.user)
        for url in ("https://localhost/test", "https://fcm.googleapis.com@localhost/test", "http://fcm.googleapis.com/test"):
            self.data["endpoint"] = url
            self.assertEqual(self.post("alta").status_code, 400)

    def test_configuracion(self):
        self.assertContains(self.client.get(reverse("accounts:ajustes")), 'id="doggerPush"')
        self.assertEqual(self.client.get(reverse("notificaciones:worker")).status_code, 200)
        self.assertEqual(self.client.get(reverse("notificaciones:manifest")).json()["scope"], "/")
        with patch.dict(os.environ, DOGGER_VAPID_KEY_FILE=""):
            self.assertIsNone(self.post("estado").json()["clave"])
            self.assertEqual(self.post("alta").status_code, 400)

    def test_abrir_push_solo_para_propietario(self):
        aviso = Notificacion.objects.create(usuario=self.user, tipo="ticket", titulo="Aviso", mensaje="Detalle", url="/tickets/123/")
        url = reverse("notificaciones:abrir_push", args=[aviso.pk])
        self.assertRedirects(self.client.get(url), "/tickets/123/", fetch_redirect_response=False)
        otro = Usuario.objects.create_user(email="otro@example.org", nombre="Otro", rol="usuario")
        self.client.force_login(otro)
        self.assertEqual(self.client.get(url).status_code, 404)

    @patch("requests.Session.post")
    def test_envio_cifrado(self, post):
        self.post("alta")
        aviso = Notificacion.objects.create(usuario=self.user, tipo="ticket", titulo="privado", mensaje="detalle")
        res = Response()
        res.status_code = 201
        post.return_value = res
        self.assertEqual(procesar(configuracion()), (1, 0))
        self.assertEqual(procesar(configuracion()), (0, 0))
        post.assert_called_once()
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertIn("vapid", str(post.call_args.kwargs["headers"]).lower())
        self.assertNotIn(b"privado", post.call_args.kwargs["data"])
        self.assertEqual(SuscripcionPush.objects.get().ultimo, aviso.pk)
        self.post("baja")
        self.assertFalse(SuscripcionPush.objects.exists())

    @patch("requests.Session.post")
    def test_expirada(self, post):
        self.post("alta")
        Notificacion.objects.create(usuario=self.user, tipo="ticket", titulo="aviso", mensaje="detalle")
        res = Response()
        res.status_code = 410
        res._content = b"gone"
        post.return_value = res
        self.assertEqual(procesar(configuracion()), (0, 1))
        self.assertFalse(SuscripcionPush.objects.exists())
