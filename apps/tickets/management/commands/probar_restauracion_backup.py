import os
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import django
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from apps.tickets.services.backups import MAX_BYTES, _clave, descifrar_base, directorio_privado, verificar_backup


class Command(BaseCommand):
    help = 'Restaura únicamente una copia SQLite y archivos media en un directorio nuevo y aislado.'

    def add_arguments(self, parser):
        parser.add_argument('archivo')
        parser.add_argument('--destino', required=True)
        parser.add_argument('--confirmar', required=True, choices=['RESTAURAR-AISLADO'])

    def handle(self, *args, **options):
        nombre = options['archivo']
        if Path(nombre).name != nombre or not nombre.startswith('dogger_') or not nombre.endswith('.zip'):
            raise CommandError('Nombre de copia inválido.')
        carpeta = directorio_privado()
        zip_path = carpeta / nombre
        if zip_path.is_symlink() or not zip_path.is_file():
            raise CommandError('Copia no encontrada.')
        manifest = verificar_backup(zip_path)
        if manifest.get('metodo_base_datos') != 'sqlite_nativo':
            raise CommandError('La restauración de prueba automática solo admite SQLite nativo; otros motores requieren un destino aislado y herramientas propias.')
        if manifest.get('migraciones_pendientes') != 0:
            raise CommandError('La copia indica migraciones pendientes o no registra su estado; revisa compatibilidad antes de restaurar.')
        version = str(manifest.get('django', '')).split('.')[:2]
        if version != django.get_version().split('.')[:2]:
            raise CommandError('La versión de Django de la copia no coincide con este entorno.')
        aplicadas = sorted(f'{app}:{nombre}' for app, nombre in MigrationExecutor(connection).loader.applied_migrations if app in {'tickets', 'accounts', 'programador', 'notificaciones'})
        if manifest.get('migraciones_aplicadas') != aplicadas:
            raise CommandError('Las migraciones de la copia no coinciden con este entorno; usa una versión compatible para la prueba.')
        destino = Path(options['destino']).expanduser()
        if not destino.is_absolute() or destino.exists():
            raise CommandError('El destino debe ser una ruta absoluta nueva.')
        real = destino.resolve()
        for valor in (settings.BASE_DIR, settings.MEDIA_ROOT, settings.STATIC_ROOT, carpeta):
            if valor:
                prohibida = Path(valor).resolve()
                if real == prohibida or prohibida in real.parents or real in prohibida.parents:
                    raise CommandError('El destino no está aislado del proyecto o del almacenamiento activo.')
        if 'public_html' in {p.lower() for p in real.parts}:
            raise CommandError('El destino no puede ser público.')
        destino.mkdir(mode=0o700, parents=True, exist_ok=False)
        with zipfile.ZipFile(zip_path) as z:
            for item in manifest['archivos']:
                ruta = item['ruta']
                if ruta != 'database/database.sqlite3.aesgcm' and not ruta.startswith('media/'):
                    continue
                target = destino / ('database/database.sqlite3' if ruta.endswith('.sqlite3.aesgcm') else ruta)
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with z.open(ruta) as fuente, target.open('xb') as salida:
                    if ruta.endswith('.sqlite3.aesgcm'):
                        descifrar_base(fuente, salida, _clave())
                    else:
                        copiado = 0
                        while bloque := fuente.read(1024 * 1024):
                            copiado += len(bloque)
                            if copiado > MAX_BYTES:
                                raise CommandError('Tamaño de extracción excedido.')
                            salida.write(bloque)
                os.chmod(target, 0o600)
        db = destino / 'database' / 'database.sqlite3'
        if not db.is_file():
            raise CommandError('La copia no contiene una base SQLite.')
        with closing(sqlite3.connect(str(db))) as cx:
            if cx.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise CommandError('La comprobación de SQLite falló.')
            tablas = {row[0] for row in cx.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.stdout.write(self.style.SUCCESS(f'Restauración aislada verificada; {len(tablas)} tablas. No se modificó la base activa.'))
