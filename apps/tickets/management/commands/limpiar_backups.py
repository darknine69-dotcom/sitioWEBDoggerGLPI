import hashlib
import re
import shutil
import time
from django.core.management.base import BaseCommand
from django.utils import timezone
from apps.tickets.models import ProgramaBackup, RegistroBackup, TrabajoBackup
from apps.tickets.services.backups import directorio_privado, verificar_backup


class Command(BaseCommand):
    help = 'Previsualiza o aplica la retención a copias registradas y verificadas.'

    def add_arguments(self, parser):
        parser.add_argument('--aplicar', action='store_true', help='Elimina las copias candidatas; sin este indicador solo muestra la lista.')
        parser.add_argument('--temporales', action='store_true', help='Incluye temporales propios de más de dos horas, solo si contienen archivos esperados.')

    def handle(self, *args, **options):
        carpeta = directorio_privado()
        bloqueo = carpeta / '.dogger_backup_lock'
        try:
            bloqueo.mkdir(mode=0o700)
        except FileExistsError:
            self.stdout.write('Hay un procesador activo o un bloqueo pendiente de revisión.')
            return
        try:
            if options['temporales']:
                permitidos = {'backup.zip', 'database.sqlite3', 'database.sqlite3.aesgcm', 'database.sql', 'database.sql.aesgcm', 'django-fixtures.json', 'django-fixtures.json.aesgcm', 'mysql.cnf'}
                for temporal in carpeta.iterdir():
                    if not re.fullmatch(r'\.dogger_tmp_[a-z0-9_]{8}', temporal.name) or temporal.is_symlink() or not temporal.is_dir() or temporal.resolve().parent != carpeta.resolve():
                        continue
                    if time.time() - temporal.stat().st_mtime < 7200:
                        continue
                    items = list(temporal.iterdir())
                    if any(item.is_symlink() or not item.is_file() or item.name not in permitidos for item in items):
                        continue
                    self.stdout.write(('Eliminar temporal: ' if options['aplicar'] else 'Temporal candidato: ') + temporal.name)
                    if options['aplicar']:
                        shutil.rmtree(temporal)
            for tipo in ('db', 'media', 'source', 'full'):
                politica = ProgramaBackup.objects.filter(destino='hosting', tipo=tipo, habilitado=True).order_by('-retencion').first()
                if not politica:
                    continue
                validos = []
                for job in TrabajoBackup.objects.filter(destino='hosting', tipo=tipo, estado='completado', operacion='generar').order_by('-creado', '-pk'):
                    if not job.archivo.startswith('dogger_') or '/' in job.archivo or '\\' in job.archivo:
                        continue
                    ruta = carpeta / job.archivo
                    if ruta.is_symlink() or not ruta.is_file():
                        continue
                    try:
                        verificar_backup(ruta)
                        sha = hashlib.sha256()
                        with ruta.open('rb') as f:
                            for bloque in iter(lambda: f.read(1024 * 1024), b''):
                                sha.update(bloque)
                        if sha.hexdigest() != job.checksum:
                            continue
                    except Exception:
                        continue
                    validos.append((job, ruta))
                conservar = max(1, politica.retencion)
                for job, ruta in validos[conservar:]:
                    if job.protegido:
                        continue
                    self.stdout.write(('Eliminar: ' if options['aplicar'] else 'Candidata: ') + job.archivo)
                    if options['aplicar']:
                        reclamado = TrabajoBackup.objects.filter(pk=job.pk, estado='completado', protegido=False).update(estado='eliminando')
                        if not reclamado:
                            continue
                        try:
                            ruta.unlink()
                        except OSError:
                            TrabajoBackup.objects.filter(pk=job.pk, estado='eliminando').update(estado='completado')
                            raise
                        TrabajoBackup.objects.filter(pk=job.pk, estado='eliminando').update(estado='eliminado', finalizado=timezone.now())
                        RegistroBackup.objects.create(accion='retencion', archivo=job.archivo, actor_nombre='Sistema', detalle=f'Trabajo {job.pk}')
        finally:
            bloqueo.rmdir()
