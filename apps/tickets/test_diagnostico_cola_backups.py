import errno
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.tickets.management.commands.procesar_backups import _detalle_error
from apps.tickets.services.backups import BackupError, _base_datos


class DiagnosticoColaBackupsTest(SimpleTestCase):
    def test_errores_de_sistema_no_publican_rutas(self):
        permisos = _detalle_error(PermissionError(errno.EACCES, 'privado', '/ruta/privada'))
        espacio = _detalle_error(OSError(errno.ENOSPC, 'lleno', '/ruta/privada'))
        self.assertIn('Permisos insuficientes', permisos)
        self.assertIn('espacio', espacio)
        self.assertNotIn('/ruta/privada', permisos + espacio)

    def test_mysql_fallo_de_permisos_sin_exponer_salida_del_ejecutable(self):
        conexion = SimpleNamespace(vendor='mysql', settings_dict={'USER': 'cuenta', 'PASSWORD': 'clave-privada', 'HOST': 'localhost', 'PORT': 3306, 'NAME': 'prueba'})
        resultado = SimpleNamespace(returncode=1, stderr=b'Access denied for clave-privada')
        with TemporaryDirectory() as temporal, patch('apps.tickets.services.backups.connection', conexion), patch('apps.tickets.services.backups.shutil.which', return_value='herramienta'), patch('apps.tickets.services.backups.subprocess.run', return_value=resultado), patch.dict('os.environ', {'DOGGER_BACKUP_DB_MODE': 'nativo'}):
            with self.assertRaises(BackupError) as error:
                _base_datos(Path(temporal))
            self.assertIn('permisos', str(error.exception))
            self.assertNotIn('clave-privada', str(error.exception))
            self.assertFalse((Path(temporal) / 'mysql.cnf').exists())
