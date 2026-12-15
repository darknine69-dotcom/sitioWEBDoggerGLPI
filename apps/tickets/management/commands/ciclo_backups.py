"""Encola lo programado y después procesa los trabajos pendientes."""
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from apps.tickets.services.backups import directorio_privado


class Command(BaseCommand):
    help = 'Ejecuta un ciclo de programación y procesamiento de backups para Cron.'

    def handle(self, *args, **options):
        call_command('ejecutar_backups_programados', stdout=self.stdout, stderr=self.stderr)
        if (directorio_privado() / '.dogger_backup_lock').exists():
            raise CommandError('Hay un procesador activo o un bloqueo pendiente de revisión; no se procesó la cola.')
        call_command('procesar_backups', stdout=self.stdout, stderr=self.stderr)
