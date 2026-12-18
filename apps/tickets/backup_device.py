"""Descarga HTTPS de un solo uso. No publica rutas ni crea trabajos de cola."""
import hashlib
import os
import queue
import tempfile
import threading
import re
import secrets
import time
import zipfile
from contextlib import closing
from datetime import timedelta
from pathlib import PureWindowsPath

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.files import locks
from django.db import connections, transaction
from django.http import JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.debug import sensitive_variables

from .backup_stream import sequence, MAX_BYTES, MAX_SEGUNDOS
from .models import RegistroBackup, TrabajoBackup

SALT = 'dogger.descarga.v1'
CHUNK = 1024 * 1024
LABELS = {
    'cancelando': 'Cancelación solicitada. Esperando el cierre del exportador.',
    'cancelada': 'Descarga cancelada. Descarta el archivo parcial.',
    'verificada': 'Descarga finalizada y verificada en este dispositivo.',
    'preparando': 'Preparando transferencia',
    'descargando': 'Descargando',
    'interrumpida': 'Descarga interrumpida',
    'enviada': 'Transferencia enviada; confirma el archivo descargado.',
}


def binding(request):
    return salted_hmac(SALT, f'{request.user.pk}:{request.session.session_key}').hexdigest()


def issue(request):
    return signing.dumps([binding(request), secrets.token_hex(16)], salt=SALT)


def reference(request):
    ticket = request.POST.get('transferencia', '')
    if len(ticket) > 512 or not ticket.isascii():
        raise signing.BadSignature
    owner, ref = signing.loads(ticket, salt=SALT,
                               max_age=MAX_SEGUNDOS + 900)
    if not secrets.compare_digest(owner, binding(request)):
        raise signing.BadSignature
    return ref


def records(request, ref):
    return RegistroBackup.objects.filter(actor=request.user, archivo='web_' + ref + '.zip')


def record(user, filename, state, detail=''):
    return RegistroBackup.objects.create(actor=user, actor_nombre=user.nombre or user.email,
                                  archivo=filename, accion='web_' + state, detalle=detail)


ACTIVE = ('web_preparando', 'web_descargando', 'web_cancelando')
IDLE = 90
WATCH = 2


def guard(user):
    # Un inodo estable por administrador en el mismo host Passenger. Nunca desvincular.
    name = salted_hmac('dogger.web.guard', str(user.pk)).hexdigest()
    fd = os.open(os.path.join(tempfile.gettempdir(), 'dogger-' + name + '.lock'),
                 os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    handle = os.fdopen(fd, 'r+b')
    try:
        if locks.lock(handle, locks.LOCK_EX | locks.LOCK_NB):
            return handle
    except Exception:
        handle.close()
        raise
    handle.close()
    return None


def latest(user, filename):
    return RegistroBackup.objects.filter(actor=user, archivo=filename).order_by('-pk').first()


def reservations(user):
    # Solo las aperturas cuyo último evento todavía no es terminal.
    from django.db.models import OuterRef, Subquery
    events = RegistroBackup.objects.filter(actor=user)
    last = events.filter(archivo=OuterRef('archivo')).order_by('-pk').values('accion')[:1]
    return events.filter(accion='web_preparando').annotate(last=Subquery(last)).filter(last__in=ACTIVE)


def monitor(request):
    for start in reservations(request.user).order_by('-pk'):
        if start.detalle.endswith(':' + binding(request)):
            return signing.dumps([binding(request), start.archivo[4:-4]], salt=SALT)
        return 'ocupada'
    return ''


def reconcile(user):
    # Llamar solo con la fila de usuario Y el bloqueo físico adquiridos.
    for start in reservations(user):
        if ':' not in start.detalle and start.fecha > timezone.now() - timedelta(seconds=MAX_SEGUNDOS+60):
            return False  # versión anterior sin bloqueo físico
        state = 'cancelada' if start.last == 'web_cancelando' else 'interrumpida'
        record(user, start.archivo, state, 'Reserva sin exportador activo')
    return True


def lock_user(user):
    get_user_model().objects.select_for_update().get(pk=user.pk)


def status(request):
    action = request.POST.get('accion_web', '')
    if action not in ('', 'cancelar', 'verificar', 'revisar'):
        return JsonResponse({'error': 'Acción inválida.'}, status=400)
    try:
        ref = reference(request)
    except signing.BadSignature:
        return JsonResponse({'error': 'Solicitud caducada.'}, status=403)
    user = request.user
    filename = 'web_' + ref + '.zip'
    with transaction.atomic():
        lock_user(user)
        row = latest(user, filename)
        if action == 'cancelar' and (not row or row.accion in ACTIVE[:2]):
            # También invalida un POST de inicio que todavía no adquirió la fila.
            if not row:
                row = record(user, filename, 'cancelada', 'Antes de iniciar')
            else:
                row = record(user, filename, 'cancelando')
        if action == 'revisar' or (row and row.accion in ACTIVE):
            handle = guard(user)
            if handle:
                with handle:
                    free = reconcile(user)
            else:
                free = False
            if action == 'revisar':
                msg = ('Sin reservas activas. Puedes iniciar otra descarga.' if free else
                       'Reserva en uso o anterior aún vigente. No se ha detenido ningún proceso.')
                return JsonResponse(dict(estado='libre' if free else 'ocupada', mensaje=msg, siguiente=issue(request)))
            row = latest(user, filename)
        if action == 'verificar':
            proof = request.POST.get('cadena', '')
            if (not row or row.accion not in ('web_enviada', 'web_verificada')
                    or not re.fullmatch('[0-9a-f]{64}', proof)
                    or not secrets.compare_digest(row.detalle.partition(':')[2], proof)):
                return JsonResponse({'error': 'Archivo no coincidente.'}, status=409)
            if row.accion == 'web_enviada':
                row = record(user, filename, 'verificada', row.detalle)
    state = row.accion[4:] if row else 'preparando'
    if not row:
        try:
            signing.loads(request.POST['transferencia'], salt=SALT, max_age=900)
        except signing.BadSignature:
            state = 'interrumpida'
    data = dict(estado=state, mensaje=LABELS[state])
    if 'web_' + state not in ACTIVE:
        data['siguiente'] = issue(request)
    if state == 'enviada':
        data['sha256'] = row.detalle.partition(':')[0]
    return JsonResponse(data)


class Sink:
    """Salida no posicionable. El directorio central se limita por número de entradas."""
    def __init__(self):
        self.data = bytearray()
        self.size = 0
        self.start = time.monotonic()

    def write(self, data):
        self.size += len(data)
        if self.size > MAX_BYTES or time.monotonic() - self.start > MAX_SEGUNDOS:
            raise ValueError
        self.data.extend(data)
        return len(data)

    def flush(self):
        pass

    def drain(self):
        if self.data:
            data = bytes(self.data)
            self.data.clear()
            yield data


def allowed(name):
    parts = name.split('/')
    if len(parts) < 2 or len(name.encode()) > 1024 or any(
            not p or p.startswith('.') or p.endswith((' ', '.')) or PureWindowsPath(p).is_reserved()
            or re.search(r'[\\:<>"|?*\x00-\x1f]', p) for p in parts):
        raise ValueError
    lower = name.lower()
    if lower in ('database/database.sql', 'database/django-fixtures.json'):
        return True
    if parts[0] not in ('source', 'media'):
        raise ValueError
    return not (lower.startswith('source/config/') or lower.endswith(('/config.py', '/local_settings.py', '/secrets.py', '/config.yaml', '/config.yml', '/config.toml', '/config.xml', '/settings.json')) or lower.endswith(
        ('.env', '.cnf', '.ini', '.pem', '.key', '.p12', '.pfx', '.sqlite3', '.db', '.log', '.bak', '.sql'))
        or parts[-1].lower() in ('config.json', 'settings.py', 'web.config')
        or any(token in lower for token in ('credentials', 'secrets', 'passwords', 'id_rsa')))


def logical_database():
    return connections['default'].vendor == 'microsoft'


def logical_blocks(control):
    """Serializar en otra conexión para no mantener la auditoría dentro de la lectura."""
    from django.core.management import call_command
    vendor = connections['default'].vendor
    def interrupted():
        return control is not None and control.stop.is_set()

    def export():
        try:
            with transaction.atomic():
                if vendor == 'microsoft':
                    with connections['default'].cursor() as cursor:
                        cursor.execute('SET TRANSACTION ISOLATION LEVEL SERIALIZABLE')
                        cursor.execute('SET LOCK_TIMEOUT 10000')
                call_command('dumpdata', all=True, stdout=writer, verbosity=0,
                             exclude=['sessions.session', 'accounts.resetpasswordtoken',
                                      'tickets.tareadiferida', 'tickets.configsitio'])
                writer.flush()
            send(None)
        except Exception:
            if not closed.is_set() and not interrupted():
                send(False)
        finally:
            connections.close_all()

    channel = queue.Queue(maxsize=4)
    closed = threading.Event()

    def send(value):
        while not closed.is_set() and not interrupted():
            try:
                channel.put(value, timeout=.25)
                return
            except queue.Full:
                continue
        return

    class Writer:
        def __init__(self):
            self.buffer = bytearray()

        def write(self, text):
            if closed.is_set() or interrupted():
                raise InterruptedError
            self.buffer.extend(text.encode('utf-8'))
            while len(self.buffer) >= 65536:
                send(bytes(self.buffer[:65536]))
                del self.buffer[:65536]

        def flush(self):
            if self.buffer:
                send(bytes(self.buffer))
                self.buffer.clear()

    writer = Writer()
    worker = threading.Thread(target=export, daemon=True)
    worker.start()
    try:
        while not interrupted():
            try:
                data = channel.get(timeout=.25)
            except queue.Empty:
                if not worker.is_alive():
                    raise ValueError('Exportación lógica interrumpida')
                continue
            if data is None:
                return
            if data is False:
                raise ValueError('No se pudo leer la base lógica')
            yield data
        raise InterruptedError
    finally:
        closed.set()
        worker.join()


def device_entries(kind, control):
    if kind in ('db', 'full') and logical_database():
        yield 'database/django-fixtures.json', logical_blocks(control)
        if kind == 'db':
            return
        # No invocar el volcado MySQL en la rama SQL Server.
        for group in ('media', 'source'):
            yield from sequence(group)
    else:
        yield from (sequence(kind, control) if control else sequence(kind))


@sensitive_variables()
def archive(kind, control=None):
    sink = Sink()
    seen = set()
    total = 0
    with zipfile.ZipFile(sink, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        with closing(device_entries(kind, control)) as entries:
            for name, blocks in entries:
                with closing(blocks):
                    if not allowed(name):
                        continue
                    if name.casefold() in seen or len(seen) >= 10000:
                        raise ValueError
                    seen.add(name.casefold())
                    size = 0
                    with z.open(name, 'w', force_zip64=True) as entry:
                        for block in blocks:
                            if control and control.stop.is_set():
                                return
                            size += len(block)
                            total += len(block)
                            if total > MAX_BYTES or time.monotonic() - sink.start > MAX_SEGUNDOS:
                                raise ValueError
                            entry.write(block)
                            yield from sink.drain()
                    if not size and name.startswith('database/'):
                        raise ValueError
                    yield from sink.drain()
        if not seen or (kind in ('db','full') and not seen.intersection({'database/database.sql', 'database/django-fixtures.json'})):
            raise ValueError
    yield from sink.drain()


class Transfer:
    """El vigilante puede cerrar un iterador suspendido en la escritura WSGI."""
    def __init__(self, user, filename, kind, handle):
        self.user, self.filename, self.handle = user, filename, handle
        self.blocks = archive(kind, self)
        self.mutex = threading.Lock()
        self.stop = threading.Event()
        self.done = threading.Event()
        self.proc = None
        self.start = self.progress = time.monotonic()
        self.digest = hashlib.sha256()
        self.chain = b''
        self.pending = bytearray()

    def active(self):
        return not self.stop.is_set() and latest(self.user, self.filename).accion == 'web_descargando'

    def watch(self):
        try:
            while not self.done.wait(WATCH):
                now = time.monotonic()
                try:
                    abort = now-self.progress >= IDLE or now-self.start >= MAX_SEGUNDOS or not self.active()
                except Exception:
                    abort = True
                if abort:
                    self.stop.set()
                    proc = self.proc
                    try:
                        if proc is not None and proc.poll() is None:
                            proc.kill()
                    finally:
                        self.close()
                    return
        finally:
            connections.close_all()

    def close(self, sent=False):
        with self.mutex:
            if self.done.is_set():
                return
            self.done.set()
            try:
                self.blocks.close()
                with transaction.atomic():
                    lock_user(self.user)
                    row = latest(self.user, self.filename)
                    if row.accion == 'web_cancelando':
                        record(self.user, self.filename, 'cancelada')
                    elif row.accion == 'web_descargando':
                        if sent and not self.stop.is_set():
                            if self.pending:
                                self.chain = hashlib.sha256(self.chain + self.pending).digest()
                            record(self.user, self.filename, 'enviada', self.digest.hexdigest()+':'+self.chain.hex())
                        else:
                            record(self.user, self.filename, 'interrumpida')
                    self.handle.close()
            finally:
                self.handle.close()

    def advance(self):
        with self.mutex:
            if self.done.is_set() or self.stop.is_set():
                return None
            self.progress = time.monotonic()
            block = next(self.blocks, None)
            if block is not None:
                self.digest.update(block)
                self.pending.extend(block)
                while len(self.pending) >= CHUNK:
                    self.chain = hashlib.sha256(self.chain + self.pending[:CHUNK]).digest()
                    del self.pending[:CHUNK]
            return block

    def __iter__(self):
        try:
            block = self.first
            while block is not None:
                # Incluso el primer bloque precargado puede haber sido revocado.
                if self.done.is_set() or not self.active():
                    return
                yield block
                if self.done.is_set() or not self.active():
                    return
                block = self.advance()
            self.close(sent=True)
        finally:
            self.close()


@sensitive_variables()
def download(request, authenticate):
    from django.contrib import messages
    from django.shortcuts import redirect

    def fail(text):
        messages.error(request, text)
        return redirect('tickets:backups')

    try:
        ref = reference(request)
        signing.loads(request.POST['transferencia'], salt=SALT, max_age=900)
    except signing.BadSignature:
        return fail('Solicitud inválida o caducada. Vuelve a abrir el formulario.')
    kind = request.POST.get('tipo')
    if kind not in dict(TrabajoBackup.TIPO):
        return fail('Selecciona un tipo de copia válido.')
    if request.POST.get('acepto_zip_local') != '1' or request.POST.get('zip_protegido') or 'clave_zip' in request.POST:
        return fail('Confirma que deseas descargar un ZIP sin cifrar en este dispositivo.')
    logical = kind in ('db', 'full') and logical_database()
    if logical and request.POST.get('acepto_logico') != '1':
        return fail('Confirma el formato lógico de SQL Server antes de descargar.')
    if not authenticate(request):
        return redirect('tickets:backups')
    filename = 'web_' + ref + '.zip'
    handle = None
    try:
        with transaction.atomic():
            lock_user(request.user)
            if records(request, ref).exists():
                return fail('Esta solicitud ya fue utilizada.')
            recent = RegistroBackup.objects.filter(actor=request.user, accion='web_preparando',
                        fecha__gte=timezone.now()-timedelta(minutes=5))
            if recent.count() >= 4:
                return fail('Límite de descargas. Intenta en unos minutos.')
            handle = guard(request.user)
            if not handle:
                return fail('Ya hay una transferencia en curso.')
            if not reconcile(request.user):
                handle.close()
                return fail('Hay una reserva anterior vigente.')
            record(request.user, filename, 'preparando', kind + ':' + binding(request))
            record(request.user, filename, 'descargando', kind)
        body = Transfer(request.user, filename, kind, handle)
        try:
            threading.Thread(target=body.watch, daemon=True).start()
            body.first = body.advance()
            if not body.first:
                raise ValueError
        except Exception:
            body.close()
            raise
    except Exception:
        if handle:
            handle.close()
        if logical:
            return fail('No se pudo exportar SQL Server a JSON. Comprueba la lectura de las tablas y los bloqueos de la base.')
        return fail('No se pudo iniciar la transferencia. Revisa los archivos, el motor y los permisos de exportación.')

    response = StreamingHttpResponse(body, content_type='application/zip')
    response['Content-Disposition'] = f'attachment; filename="dogger_{kind}_{ref[:12]}.zip"'
    response['X-Accel-Buffering'] = 'no'
    response['Content-Encoding'] = 'identity'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store, no-transform'
    return response
