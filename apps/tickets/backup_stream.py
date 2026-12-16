"""Canal de salida exclusivo del agente. Nunca acepta rutas del cliente."""
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import threading
import time
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_POST

from .models import ProgramaBackup, RegistroBackup, TrabajoBackup
from .services.backups import MAX_BYTES, MAX_SEGUNDOS, _archivos

BLOCK = 128 * 1024
LEASE = timedelta(seconds=MAX_SEGUNDOS + 600)


def disponible():
    return bool(re.fullmatch('[a-f0-9]{64}', os.getenv('DOGGER_AGENT_SHA256', '')))


def mysql_blocks():
    if connection.vendor != 'mysql':
        raise ValueError('Se requiere MySQL')
    with connection.cursor() as cursor:
        cursor.execute("SELECT ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'")
        engines = cursor.fetchall()
        if not engines or any(row[0] != 'InnoDB' for row in engines):
            raise ValueError('Se requieren tablas InnoDB')
    exe = shutil.which('mariadb-dump') or shutil.which('mysqldump')
    cfg = connection.settings_dict
    if not exe or not re.fullmatch(r'[\w$][\w$-]*', cfg['NAME']):
        raise ValueError('Herramienta o base incorrecta')
    # Archivo de opciones gestionado por el operador, nunca creado en el proyecto.
    opt = Path(os.environ['DOGGER_AGENT_MY_CNF'])
    if not opt.is_absolute() or opt.is_symlink() or not opt.is_file():
        raise ValueError('Opciones inválidas')
    if os.name == 'posix' and (opt.stat().st_mode & 0o077 or opt.stat().st_uid != os.getuid()):
        raise PermissionError
    if any(root and opt.resolve().is_relative_to(Path(root).resolve())
           for root in (settings.BASE_DIR, settings.MEDIA_ROOT, settings.STATIC_ROOT)):
        raise PermissionError
    args = [exe, '--defaults-file=' + str(opt), '--single-transaction', '--quick',
            '--skip-lock-tables', '--no-tablespaces', '--hex-blob', '--routines', '--events', '--triggers']
    if 'mariadb' not in Path(exe).name.lower():
        args += ['--set-gtid-purged=OFF']
    host = cfg.get('HOST') or 'localhost'
    args += ['--socket=' + host] if host.startswith('/') else ['--host=' + host, '--port=' + str(cfg.get('PORT') or 3306)]
    args.append(cfg['NAME'])
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          stdin=subprocess.DEVNULL) as proc:
        timer = threading.Timer(MAX_SEGUNDOS, proc.kill)
        timer.start()
        try:
            yield from iter(lambda: proc.stdout.read(BLOCK), b'')
            if proc.wait():
                raise RuntimeError('Volcado incompleto')
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


def inventory(kind):
    files = {}
    for group, root in [('media', settings.MEDIA_ROOT), ('source', settings.BASE_DIR)]:
        if kind not in (group, 'full'):
            continue
        if not root or not Path(root).is_dir() or Path(root).is_symlink():
            raise ValueError('Origen no disponible')
        for path, name in _archivos(Path(root), fuente=group == 'source', estricto=True):
            if any(part.startswith('.') for part in name.split('/')):
                continue
            if not path.resolve().is_relative_to(Path(root).resolve()) or path.resolve() != Path(root).resolve() / name:
                raise ValueError('Ruta inválida')
            info = path.stat()
            if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
                raise ValueError('Origen no regular')
            files[group + '/' + name] = (path, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            if len(files) > 50000:
                raise ValueError('Demasiados archivos')
    return files


def read_file(meta):
    path, *expected = meta
    with path.open('rb') as f:
        info = os.fstat(f.fileno())
        if [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns] != expected or path.is_symlink():
            raise ValueError('Archivo cambiado')
        yield from iter(lambda: f.read(BLOCK), b'')


def sequence(kind):
    files = inventory(kind)
    if kind in ('db', 'full'):
        yield 'database/database.sql', mysql_blocks()
    for name, meta in files.items():
        yield name, read_file(meta)
    if inventory(kind) != files:
        raise ValueError('Inventario cambió durante la copia')


def frames(kind):
    yield b'DOG1' + kind.encode().ljust(6)
    for name, chunks in sequence(kind):
        encoded = name.encode()
        if len(encoded) > 1024:
            raise ValueError
        yield len(encoded).to_bytes(2, 'big') + encoded
        size = 0
        try:
            for chunk in chunks:
                size += len(chunk)
                yield len(chunk).to_bytes(4, 'big') + chunk
        finally:
            chunks.close()
        if not size and name.startswith('database/'):
            raise ValueError
        yield bytes(4)
    yield bytes(2)


def audit(job, action):
    RegistroBackup.objects.create(accion=action, actor_nombre='Agente Windows',
                                  archivo=job.archivo, detalle=f'Trabajo {job.pk}, intento {job.intento}')


def retry(job):
    job.estado = 'fallido' if job.intento >= 3 else 'pendiente'
    job.error = 'Transferencia interrumpida. Comprueba conexión, espacio y permisos de exportación.'
    job.finalizado = timezone.now() if job.estado == 'fallido' else None
    job.save()
    audit(job, job.estado)


def stream(job):
    start = time.monotonic()
    digest = hashlib.sha256()
    total = 0
    rows = TrabajoBackup.objects.filter(pk=job.pk, transferencia=job.transferencia, estado='ejecutando')
    try:
        for block in frames(job.tipo):
            total += len(block)
            if total > MAX_BYTES or time.monotonic() - start > MAX_SEGUNDOS:
                raise ValueError
            digest.update(block)
            yield block
        if rows.update(estado='verificando', sha_flujo=digest.hexdigest()):
            yield digest.digest()
    except (Exception, GeneratorExit):
        with transaction.atomic():
            current = rows.select_for_update().first()
            if current:
                retry(current)
        return


@csrf_exempt
@never_cache
@require_POST
@sensitive_variables()
def endpoint(request):
    token = request.headers.get('Authorization', '')
    if not (request.is_secure() and disponible() and re.fullmatch(r'Bearer [a-f0-9]{64}', token)
            and hmac.compare_digest(hashlib.sha256(token[7:].encode()).hexdigest(), os.environ['DOGGER_AGENT_SHA256'])):
        return HttpResponse(status=403)
    if not re.fullmatch(r'[0-9]{1,4}', request.META.get('CONTENT_LENGTH') or '') or int(request.META['CONTENT_LENGTH']) > 2048:
        return HttpResponse(status=413)
    try:
        data = json.loads(request.body)
        action = data['action']
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)
    now = timezone.now()
    bucket = 'dogger:agent:' + str(int(time.time()) // 60)
    cache.add(bucket, 0, 120)
    if cache.incr(bucket) > 60:
        return HttpResponse(status=429)
    with transaction.atomic():
        jobs = TrabajoBackup.objects.select_for_update().filter(destino='windows', operacion='generar')
        if action == 'pull':
            job = jobs.filter(estado__in=['pendiente', 'ejecutando', 'verificando']).order_by('pk').first()
            if not job:
                return HttpResponse(status=204)
            if job.estado != 'pendiente':
                if job.iniciado and job.iniciado > now - LEASE:
                    return HttpResponse(status=204)
                retry(job)
                if job.estado == 'fallido':
                    return HttpResponse(status=204)
            job.estado, job.iniciado = 'ejecutando', now
            job.transferencia, job.sha_flujo = secrets.token_hex(32), ''
            job.intento += 1
            job.error = ''
            job.save()
            audit(job, 'transmitiendo')
            response = StreamingHttpResponse(stream(job), content_type='application/octet-stream')
            response['X-Job'] = str(job.pk)
            response['X-Kind'] = job.tipo
            response['X-Lease'] = job.transferencia
            response['X-Accel-Buffering'] = 'no'
            response['Content-Encoding'] = 'identity'
            return response
        if type(data.get('job')) is not int or not 0 < data['job'] < 2**63:
            return HttpResponse(status=400)
        job = jobs.filter(pk=data['job']).first()
        if not job or not job.transferencia or data.get('lease') != job.transferencia:
            return HttpResponse(status=409)
        if action == 'fail' and job.estado in ('ejecutando', 'verificando'):
            retry(job)
            return HttpResponse(status=204)
        if action == 'pruned' and job.estado in ('completado', 'eliminado') and job.checksum == data.get('sha'):
            if job.estado != 'eliminado':
                job.estado = 'eliminado'
                job.save()
                audit(job, 'retencion_windows')
            return HttpResponse(status=204)
        if (action != 'ack' or job.estado not in ('verificando', 'completado') or
                not job.sha_flujo or job.sha_flujo != data.get('stream') or
                not re.fullmatch('[a-f0-9]{64}', str(data.get('sha', ''))) or
                type(data.get('size')) is not int or not 0 < data['size'] < MAX_BYTES * 2):
            return HttpResponse(status=409)
        if job.estado == 'verificando':
            job.archivo = f'dogger_{job.tipo}_{job.pk}.dg'
            job.checksum, job.tamano = data['sha'], data['size']
            job.finalizado = job.verificado_en = now
            job.integridad, job.estado = 'correcta', 'completado'
            job.save()
            audit(job, 'confirmado_windows')
        elif (job.checksum, job.tamano) != (data['sha'], data['size']):
            return HttpResponse(status=409)
        program = ProgramaBackup.objects.filter(destino='windows', tipo=job.tipo, habilitado=True).first()
        return JsonResponse({'keep': program.retencion if program else None})

