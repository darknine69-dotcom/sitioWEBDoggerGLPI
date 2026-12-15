from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class UsuariosMasivosTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(email='admin-masivo@example.invalid', nombre='Admin', password='x', rol='admin')
        self.user = User.objects.create_user(email='usuario-masivo@example.invalid', nombre='Usuario', password='x', rol='usuario')
        self.tecnico = User.objects.create_user(email='tecnico-masivo@example.invalid', nombre='Técnico', password='x', rol='tecnico')
        self.url = reverse('tickets:usuarios_accion_masiva')

    def test_admin_desactiva_cuentas_seleccionadas(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {'accion': 'desactivar', 'usuarios': [self.user.pk, self.tecnico.pk]})
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.tecnico.refresh_from_db()
        self.assertFalse(self.user.activo or self.user.is_active)
        self.assertFalse(self.tecnico.activo or self.tecnico.is_active)

    def test_impide_incluir_la_cuenta_propia_sin_cambios_parciales(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, {'accion': 'eliminar', 'usuarios': [self.admin.pk, self.user.pk]})
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_tecnico_no_puede_ejecutar_accion(self):
        self.client.force_login(self.tecnico)
        self.assertEqual(self.client.post(self.url, {'accion': 'eliminar', 'usuarios': [self.user.pk]}).status_code, 403)
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_eliminacion_seleccionada_no_afecta_otras_cuentas(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, {'accion': 'eliminar', 'usuarios': [self.user.pk]})
        self.assertFalse(get_user_model().objects.filter(pk=self.user.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.tecnico.pk).exists())
