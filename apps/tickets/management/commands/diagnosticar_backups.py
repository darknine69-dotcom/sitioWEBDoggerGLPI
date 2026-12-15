from django.core.management.base import BaseCommand, CommandError
from apps.tickets.backup_config import diagnostico


class Command(BaseCommand):
    help = 'Comprueba la configuración de backups sin mostrar rutas ni secretos.'

    def handle(self, *args, **options):
        estado = diagnostico()
        self.stdout.write('Entorno: directorio %s; clave %s.' % tuple('presente' if estado[k] else 'ausente' for k in ('entorno_directorio', 'entorno_clave')))
        self.stdout.write('Configuración efectiva: directorio %s; clave %s.' % tuple('presente' if estado[k] else 'ausente' for k in ('directorio_presente', 'clave_presente')))
        self.stdout.write('Archivo privado alternativo: ' + estado['archivo_privado'])
        self.stdout.write('Directorio: %s; lectura: %s; escritura: %s; clave: %s.' % (estado['directorio_estado'], 'sí' if estado['lectura'] else 'no', 'sí' if estado['escritura'] else 'no', estado['clave_estado']))
        if not estado['valido']:
            raise CommandError('La configuración de backups no es válida en este proceso.')
