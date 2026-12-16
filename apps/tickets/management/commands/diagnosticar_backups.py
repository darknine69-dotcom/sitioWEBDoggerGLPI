from django.core.management.base import BaseCommand, CommandError
from apps.tickets.backup_config import diagnostico
import shutil
from django.conf import settings
from django.db import DatabaseError, connection
from pathlib import Path


class Command(BaseCommand):
    help = 'Comprueba la configuración de backups sin mostrar rutas ni secretos.'

    def handle(self, *args, **options):
        estado = diagnostico()
        self.stdout.write('Entorno: directorio %s; clave %s.' % tuple('presente' if estado[k] else 'ausente' for k in ('entorno_directorio', 'entorno_clave')))
        self.stdout.write('Configuración efectiva: directorio %s; clave %s.' % tuple('presente' if estado[k] else 'ausente' for k in ('directorio_presente', 'clave_presente')))
        self.stdout.write('Archivo privado alternativo: ' + estado['archivo_privado'])
        self.stdout.write('Directorio: %s; lectura: %s; escritura: %s; clave: %s.' % (estado['directorio_estado'], 'sí' if estado['lectura'] else 'no', 'sí' if estado['escritura'] else 'no', estado['clave_estado']))
        from apps.tickets.models import TrabajoBackup
        self.stdout.write('Motor de base de datos: ' + connection.vendor)
        if connection.vendor == 'mysql':
            self.stdout.write('Herramienta de volcado MySQL/MariaDB: ' + ('disponible' if shutil.which('mariadb-dump') or shutil.which('mysqldump') else 'no encontrada'))
        media = Path(settings.MEDIA_ROOT) if settings.MEDIA_ROOT else None
        self.stdout.write('Carpeta multimedia: ' + ('disponible' if media and media.is_dir() else 'no disponible'))
        if estado['carpeta']:
            self.stdout.write('Bloqueo del procesador: ' + ('presente (puede indicar proceso activo o bloqueo pendiente)' if (estado['carpeta'] / '.dogger_backup_lock').exists() else 'ausente'))
        try:
            self.stdout.write('Cola: %s pendiente(s), %s en ejecución, %s fallido(s).' % tuple(TrabajoBackup.objects.filter(estado=s).count() for s in ('pendiente', 'ejecutando', 'fallido')))
        except DatabaseError:
            self.stdout.write('Cola: no disponible; comprueba la conexión y las migraciones.')
        if not estado['valido']:
            raise CommandError('La configuración de backups no es válida en este proceso.')
