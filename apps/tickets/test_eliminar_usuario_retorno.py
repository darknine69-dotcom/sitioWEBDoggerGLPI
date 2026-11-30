import inspect
from unittest.mock import Mock, patch

from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from .views import usuario_eliminar


class EliminarUsuarioRetornoTests(SimpleTestCase):
    def test_conserva_pestana_y_filtros_al_eliminar(self):
        request = RequestFactory().post('/eliminar/?rol=usuario&q=tienda&estado=activo')
        request.user = Mock(pk=1)
        cuenta = Mock(pk=2, rol='usuario', nombre='Cuenta')
        cuenta.tickets_asignados.count.return_value = 0
        with patch('apps.tickets.views.get_object_or_404', return_value=cuenta), patch('apps.tickets.views.messages.success'):
            response = inspect.unwrap(usuario_eliminar)(request, 2)
        self.assertEqual(response.url, reverse('tickets:usuarios') + '?rol=usuario&q=tienda&estado=activo')
        cuenta.delete.assert_called_once()

    def test_sin_filtros_vuelve_a_la_lista(self):
        request = RequestFactory().post('/eliminar/')
        request.user = Mock(pk=1)
        cuenta = Mock(pk=2, rol='usuario', nombre='Cuenta')
        cuenta.tickets_asignados.count.return_value = 0
        with patch('apps.tickets.views.get_object_or_404', return_value=cuenta), patch('apps.tickets.views.messages.success'):
            response = inspect.unwrap(usuario_eliminar)(request, 2)
        self.assertEqual(response.url, reverse('tickets:usuarios'))
