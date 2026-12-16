from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from apps.tickets.services.backups import BackupError, directorio_privado, verificar_backup


class Command(BaseCommand):
    help = 'Verifica el manifiesto y los SHA-256 de una copia en el directorio privado.'

    def add_arguments(self, parser):
        parser.add_argument('archivo')

    def handle(self, *args, **options):
        nombre = options['archivo']
        if Path(nombre).name != nombre or not nombre.startswith('dogger_') or not nombre.endswith('.zip'):
            raise CommandError('Nombre de copia inválido.')
        ruta = directorio_privado() / nombre
        if ruta.is_symlink() or not ruta.is_file():
            raise CommandError('Copia no encontrada.')
        try:
            manifest = verificar_backup(ruta)
        except (BackupError, OSError, ValueError) as exc:
            raise CommandError('La verificación falló.') from exc
        self.stdout.write(self.style.SUCCESS(f"Copia válida: {manifest['id']}"))
