from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from types import SimpleNamespace
from unittest.mock import patch
import dns.exception
import dns.resolver

from apps.accounts.forms import UserRegisterForm


class ValidacionRegistroTests(TestCase):
    def setUp(self):
        resolver_patch = patch('apps.accounts.validacion_correo.dns.resolver.Resolver')
        self.resolver = resolver_patch.start()
        self.addCleanup(resolver_patch.stop)
        self.resolver.return_value.resolve.return_value = [SimpleNamespace(exchange='mail.example.com.')]

    def datos(self, **cambios):
        datos = {"nombre": "Ana", "email": "ana@example.com", "password1": "Bosque#Luz47Segura", "password2": "Bosque#Luz47Segura"}
        datos.update(cambios)
        return datos

    def test_rechaza_correo_mal_formado(self):
        form = UserRegisterForm(self.datos(email="ana@correo"))
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_rechaza_correo_duplicado_sin_importar_mayusculas(self):
        get_user_model().objects.create_user("Ana@example.com", "Ana", "clave")
        form = UserRegisterForm(self.datos(email="ana@example.com"))
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_rechaza_contrasena_corta_comun_o_numerica(self):
        for clave in ("Ab1!", "password123", "1234567890"):
            with self.subTest(clave=clave):
                form = UserRegisterForm(self.datos(password1=clave, password2=clave))
                self.assertFalse(form.is_valid())
                self.assertIn("password1", form.errors)

    def test_rechaza_confirmacion_distinta(self):
        form = UserRegisterForm(self.datos(password2="Otra#Clave654"))
        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_acepta_datos_validos(self):
        self.assertTrue(UserRegisterForm(self.datos()).is_valid())

    def test_rechaza_dominio_inexistente_en_registro(self):
        self.resolver.return_value.resolve.side_effect = dns.resolver.NXDOMAIN
        response = self.client.post(reverse('accounts:registro'), self.datos(email='ana@correo.extensionfalsa'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'dominio o la extensión')
        self.assertFalse(get_user_model().objects.filter(email='ana@correo.extensionfalsa').exists())

    def test_dns_temporal_no_crea_cuenta_ni_afirma_que_el_dominio_es_invalido(self):
        self.resolver.return_value.resolve.side_effect = dns.exception.Timeout
        form = UserRegisterForm(self.datos())
        self.assertFalse(form.is_valid())
        self.assertIn('Inténtalo de nuevo más tarde', str(form.errors['email']))

    def test_rechaza_dominio_con_null_mx(self):
        self.resolver.return_value.resolve.return_value = [SimpleNamespace(exchange='.')]
        form = UserRegisterForm(self.datos())
        self.assertFalse(form.is_valid())
        self.assertIn('no acepta correo', str(form.errors['email']))

    def test_acepta_dominio_sin_mx_con_direccion_a(self):
        self.resolver.return_value.resolve.side_effect = [dns.resolver.NoAnswer, [SimpleNamespace(address='192.0.2.1')]]
        self.assertTrue(UserRegisterForm(self.datos()).is_valid())
