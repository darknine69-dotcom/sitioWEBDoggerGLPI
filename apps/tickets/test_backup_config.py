import base64
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.tickets.backup_config import diagnostico


class ConfiguracionBackupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_user('diag-admin@example.invalid', 'Admin', 'pass', rol='admin')
        cls.user = User.objects.create_user('diag-user@example.invalid', 'Usuario', 'pass', rol='usuario')

    def test_entorno_valido_web_y_comando_sin_filtrar_secretos(self):
        with TemporaryDirectory() as directorio:
            key = base64.urlsafe_b64encode(b'A' * 32).decode()
            with patch.dict(os.environ, {'DOGGER_BACKUP_DIR': directorio, 'DOGGER_BACKUP_KEY': key}):
                self.client.force_login(self.admin)
                response = self.client.get(reverse('tickets:backups'))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['configuracion_valida'])
                self.assertNotContains(response, key)
                self.assertNotContains(response, directorio)
                self.assertContains(response, 'Diagnóstico seguro de configuración web')
                salida = StringIO()
                call_command('diagnosticar_backups', stdout=salida)
                self.assertNotIn(key, salida.getvalue())
                self.assertNotIn(directorio, salida.getvalue())
                self.assertIn('clave: válida', salida.getvalue())

    def test_ausente_clave_invalida_y_carpeta_inexistente(self):
        with TemporaryDirectory() as home, patch('pathlib.Path.home', return_value=Path(home)):
            with patch.dict(os.environ, {'DOGGER_BACKUP_DIR': '', 'DOGGER_BACKUP_KEY': ''}):
                self.assertEqual(diagnostico()['directorio_estado'], 'ausente')
                with self.assertRaises(CommandError):
                    call_command('diagnosticar_backups', stdout=StringIO())
            with patch.dict(os.environ, {'DOGGER_BACKUP_DIR': str(Path(home) / 'no-existe'), 'DOGGER_BACKUP_KEY': 'incorrecta'}):
                d = diagnostico()
                self.assertEqual(d['directorio_estado'], 'directorio inexistente')
                self.assertEqual(d['clave_estado'], 'inválida')
                self.client.force_login(self.admin)
                response = self.client.get(reverse('tickets:backups'))
                self.assertFalse(response.context['configuracion_valida'])
                self.assertEqual(self.client.post(reverse('tickets:crear_backup'), {'password': 'pass', 'tipo': 'media'}).status_code, 302)
                from apps.tickets.models import TrabajoBackup
                self.assertFalse(TrabajoBackup.objects.exists())

    def test_archivo_privado_compartido_con_web_y_trabajador(self):
        with TemporaryDirectory() as home:
            base = Path(home)
            privado, copias = base / '.dogger', base / 'copias'
            privado.mkdir(mode=0o700)
            copias.mkdir(mode=0o700)
            clave = base64.urlsafe_b64encode(b'B' * 32).decode()
            archivo = privado / 'backups.env'
            archivo.write_text('DOGGER_BACKUP_DIR=' + str(copias) + '\nDOGGER_BACKUP_KEY=' + clave + '\n', encoding='utf-8')
            archivo.chmod(0o600)
            with patch('pathlib.Path.home', return_value=base), patch.dict(os.environ, {'DOGGER_BACKUP_DIR': '', 'DOGGER_BACKUP_KEY': ''}):
                d = diagnostico()
                self.assertTrue(d['valido'])
                self.assertFalse(d['entorno_directorio'])
                self.client.force_login(self.admin)
                self.assertTrue(self.client.get(reverse('tickets:backups')).context['configuracion_valida'])
                call_command('diagnosticar_backups', stdout=StringIO())
                if os.name != 'nt':
                    archivo.chmod(0o644)
                    self.assertFalse(diagnostico()['valido'])

    def test_privacidad_y_rechazo_de_ruta_publica(self):
        with TemporaryDirectory() as home:
            publica = Path(home) / 'public_html' / 'backups'
            publica.mkdir(parents=True)
            with patch.dict(os.environ, {'DOGGER_BACKUP_DIR': str(publica), 'DOGGER_BACKUP_KEY': base64.urlsafe_b64encode(b'C' * 32).decode()}):
                self.assertEqual(diagnostico()['directorio_estado'], 'ruta pública o dentro del proyecto')
                self.client.force_login(self.user)
                self.assertEqual(self.client.get(reverse('tickets:backups')).status_code, 403)

    def test_comando_en_proceso_independiente(self):
        with TemporaryDirectory() as directorio:
            clave = base64.urlsafe_b64encode(b'D' * 32).decode()
            entorno = os.environ.copy()
            entorno.update({'DOGGER_BACKUP_DIR': directorio, 'DOGGER_BACKUP_KEY': clave, 'SMOKE_TEST_SQLITE': '1'})
            result = subprocess.run([sys.executable, 'manage.py', 'diagnosticar_backups'], env=entorno, capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(clave, result.stdout + result.stderr)
            self.assertNotIn(directorio, result.stdout + result.stderr)

    def test_entorno_tiene_precedencia_sobre_archivo(self):
        with TemporaryDirectory() as home:
            base = Path(home)
            carpeta = base / '.dogger'
            carpeta.mkdir(mode=0o700)
            archivo = carpeta / 'backups.env'
            archivo.write_text('DOGGER_BACKUP_DIR=privado-invalido\nDOGGER_BACKUP_KEY=clave-invalida\n', encoding='utf-8')
            archivo.chmod(0o600)
            with patch('pathlib.Path.home', return_value=base), patch.dict(os.environ, {'DOGGER_BACKUP_DIR': home, 'DOGGER_BACKUP_KEY': base64.urlsafe_b64encode(b'E' * 32).decode()}):
                self.assertTrue(diagnostico()['valido'])

    def test_distingue_fallo_de_lectura_y_escritura(self):
        with TemporaryDirectory() as directorio, patch.dict(os.environ, {'DOGGER_BACKUP_DIR': directorio, 'DOGGER_BACKUP_KEY': base64.urlsafe_b64encode(b'F' * 32).decode()}):
            with patch('apps.tickets.backup_config.os.scandir', side_effect=PermissionError):
                self.assertEqual(diagnostico()['directorio_estado'], 'sin permiso de lectura')
            with patch('apps.tickets.backup_config.tempfile.TemporaryFile', side_effect=PermissionError):
                self.assertEqual(diagnostico()['directorio_estado'], 'sin permiso de escritura')
