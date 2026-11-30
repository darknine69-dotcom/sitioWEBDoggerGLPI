from django.contrib.auth import get_user_model
from django.test import TestCase

from .forms import PerfilForm


class ValidacionPerfilTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            email="perfil@example.com", nombre="Usuario", password="clave-segura", rol="usuario"
        )
        self.data = {"nombre": "Usuario", "email": self.user.email, "telefono": "", "ubicacion": ""}

    def form(self, **changes):
        return PerfilForm({**self.data, **changes}, instance=self.user)

    def test_campos_opcionales_y_telefono_internacional(self):
        self.assertTrue(self.form().is_valid())
        self.assertTrue(self.form(telefono="+57 (310) 371-6129", ubicacion="Sede 2").is_valid())

    def test_rechaza_telefono_y_nombre_invalidos(self):
        form = self.form(nombre="123", telefono="abc123")
        self.assertFalse(form.is_valid())
        self.assertIn("nombre", form.errors)
        self.assertIn("telefono", form.errors)

    def test_correo_duplicado_sin_distinguir_mayusculas(self):
        get_user_model().objects.create_user(email="otro@example.com", nombre="Otro", password="clave")
        form = self.form(email="OTRO@example.com")
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)
