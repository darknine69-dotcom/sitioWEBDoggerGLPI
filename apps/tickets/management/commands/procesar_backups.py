import hashlib
import errno
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.tickets.models import ProgramaBackup, RegistroBackup, TrabajoBackup
from apps.tickets.services.backups import BackupError, directorio_privado, generar_backup, verificar_backup


def _detalle_error(exc):
    """Describe fallos comunes sin registrar rutas, consultas ni credenciales."""
    if isinstance(exc, BackupError):
        return str(exc)
    if isinstance(exc, PermissionError) or getattr(exc, 'errno', None) in (errno.EACCES, errno.EPERM):
        return 'Permisos insuficientes para leer el origen o escribir en el almacenamiento privado.'
    if isinstance(exc, FileNotFoundError):
        return 'No se encontró un archivo o directorio necesario; comprueba el almacenamiento y el origen.'
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return 'No hay espacio disponible para completar la copia.'
    return 'No fue posible generar la copia; revisa la configuración y los permisos.'


class Command(BaseCommand):
    help = 'Procesa la cola persistente de copias de seguridad.'

    def notificar(self, job, exito):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from apps.notificaciones.models import Notificacion
        from apps.notificaciones.services import crear
        programa = ProgramaBackup.objects.filter(tipo=job.tipo).first()
        if programa and not (programa.notificar_exito if exito else programa.notificar_error):
            return
        for admin in get_user_model().objects.filter(rol='admin', activo=True, is_active=True):
            crear(admin, Notificacion.Tipo.SISTEMA, 'Backup completado' if exito else 'Backup fallido', f'Copia {job.get_tipo_display()} · trabajo {job.pk}.', url=reverse('tickets:backups'), clave=f'backup:{job.pk}:{"ok" if exito else "error"}')

    def handle(self, *args, **options):
        carpeta = directorio_privado()
        bloqueo = carpeta / '.dogger_backup_lock'
        try:
            bloqueo.mkdir(mode=0o700)
        except FileExistsError:
            self.stdout.write('Ya hay un procesador activo o existe un bloqueo pendiente de revisión.')
            return
        try:
            while True:
                job = TrabajoBackup.objects.filter(destino='hosting', estado='pendiente').order_by('creado', 'pk').first()
                if not job:
                    break
                if not TrabajoBackup.objects.filter(pk=job.pk, estado='pendiente').update(estado='ejecutando', iniciado=timezone.now()):
                    continue
                try:
                    if job.operacion == 'verificar':
                        objetivo = TrabajoBackup.objects.filter(pk=job.objetivo_id, estado='completado', operacion='generar').first()
                        if not objetivo or not objetivo.archivo.startswith('dogger_') or '/' in objetivo.archivo or '\\' in objetivo.archivo:
                            raise BackupError('La copia ya no está disponible.')
                        ruta = carpeta / objetivo.archivo
                        if ruta.is_symlink() or not ruta.is_file():
                            raise BackupError('La copia ya no está disponible.')
                        TrabajoBackup.objects.filter(pk=job.pk).update(estado='verificando')
                        verificar_backup(ruta)
                        sha = hashlib.sha256()
                        with ruta.open('rb') as archivo:
                            for bloque in iter(lambda: archivo.read(1024 * 1024), b''):
                                sha.update(bloque)
                        if sha.hexdigest() != objetivo.checksum:
                            raise BackupError('El checksum de la copia no coincide.')
                        TrabajoBackup.objects.filter(pk=objetivo.pk, estado='completado').update(integridad='correcta', verificado_en=timezone.now())
                        TrabajoBackup.objects.filter(pk=job.pk).update(estado='completado', integridad='correcta', verificado_en=timezone.now(), finalizado=timezone.now())
                        RegistroBackup.objects.create(accion='verificacion', archivo=objetivo.archivo, actor=job.responsable, actor_nombre=job.responsable_nombre, detalle='Correcta')
                        self.stdout.write(f'Verificación {job.pk} completada.')
                        continue
                    def verificando():
                        TrabajoBackup.objects.filter(pk=job.pk).update(estado='verificando')
                    archivo, tamano, sha = generar_backup(job.tipo, job.responsable_nombre, job.nombre, job.descripcion, verificando)
                    TrabajoBackup.objects.filter(pk=job.pk).update(estado='completado', archivo=archivo, tamano=tamano, checksum=sha, finalizado=timezone.now(), verificado_en=timezone.now(), integridad='correcta', error='')
                    RegistroBackup.objects.create(accion='generado', archivo=archivo, actor=job.responsable, actor_nombre=job.responsable_nombre, detalle=f'Trabajo {job.pk}')
                    try:
                        self.notificar(job, True)
                    except Exception:
                        self.stderr.write('No fue posible registrar la notificación del backup.')
                    self.stdout.write(f'Copia {job.pk} completada.')
                except Exception as exc:
                    detalle = _detalle_error(exc)
                    TrabajoBackup.objects.filter(pk=job.pk).update(estado='fallido', error=detalle[:500], finalizado=timezone.now())
                    if job.operacion == 'verificar' and job.objetivo_id:
                        TrabajoBackup.objects.filter(pk=job.objetivo_id, estado='completado').update(integridad='fallida', verificado_en=timezone.now())
                    RegistroBackup.objects.create(accion='fallido', actor=job.responsable, actor_nombre=job.responsable_nombre, detalle=f'Trabajo {job.pk}: {detalle}'[:300])
                    try:
                        self.notificar(job, False)
                    except Exception:
                        self.stderr.write('No fue posible registrar la notificación del fallo.')
                    self.stderr.write(f'Copia {job.pk} fallida: {detalle}')
        finally:
            bloqueo.rmdir()
