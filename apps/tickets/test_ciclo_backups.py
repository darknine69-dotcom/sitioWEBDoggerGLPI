from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class CicloBackupsTest(SimpleTestCase):
    def test_programa_y_procesa_en_orden(self):
        with TemporaryDirectory() as carpeta, patch('apps.tickets.management.commands.ciclo_backups.directorio_privado', return_value=Path(carpeta)), patch('apps.tickets.management.commands.ciclo_backups.call_command') as ejecutar:
            call_command('ciclo_backups')
            self.assertEqual([llamada.args[0] for llamada in ejecutar.call_args_list], ['ejecutar_backups_programados', 'procesar_backups'])

    def test_bloqueo_no_se_elimina_ni_se_declara_procesado(self):
        with TemporaryDirectory() as carpeta:
            bloqueo = Path(carpeta) / '.dogger_backup_lock'
            bloqueo.mkdir()
            with patch('apps.tickets.management.commands.ciclo_backups.directorio_privado', return_value=Path(carpeta)), patch('apps.tickets.management.commands.ciclo_backups.call_command') as ejecutar:
                with self.assertRaises(CommandError):
                    call_command('ciclo_backups')
                self.assertTrue(bloqueo.exists())
                self.assertEqual([llamada.args[0] for llamada in ejecutar.call_args_list], ['ejecutar_backups_programados'])
