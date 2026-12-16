"""Descarga HTTPS de un solo uso. No publica rutas ni crea trabajos de cola."""
import hashlib
import re
import secrets
import time
import zipfile
from contextlib import closing
from datetime import timedelta
from pathlib import PureWindowsPath

from django.contrib.auth import get_user_model
from django.core import signing
from django.db import transaction
from django.http import JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.debug import sensitive_variables

from .backup_stream import sequence, MAX_BYTES, MAX_SEGUNDOS
from .models import RegistroBackup, TrabajoBackup

SALT = 'dogger.descarga.v1'
CHUNK = 1024 * 1024
LABELS = {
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
    RegistroBackup.objects.create(actor=user, actor_nombre=user.nombre or user.email,
                                  archivo=filename, accion='web_' + state, detalle=detail)


def status(request):
    try:
        ref = reference(request)
    except signing.BadSignature:
        return JsonResponse({'error': 'Solicitud caducada.'}, status=403)
    row = records(request, ref).order_by('-pk').first()
    state = row.accion[4:] if row else 'preparando'
    if not row:
        try:
            signing.loads(request.POST['transferencia'], salt=SALT, max_age=900)
        except signing.BadSignature:
            state = 'interrumpida'
    if row and state in ('preparando', 'descargando') and row.fecha < timezone.now() - timedelta(seconds=MAX_SEGUNDOS+60):
        state = 'interrumpida'
    data = dict(estado=state, mensaje=LABELS[state])
    if state == 'enviada':
        data['sha256'], data['cadena'] = row.detalle.split(':')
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
    if lower == 'database/database.sql':
        return True
    if parts[0] not in ('source', 'media'):
        raise ValueError
    return not (lower.startswith('source/config/') or lower.endswith(('/config.py', '/local_settings.py', '/secrets.py', '/config.yaml', '/config.yml', '/config.toml', '/config.xml', '/settings.json')) or lower.endswith(
        ('.env', '.cnf', '.ini', '.pem', '.key', '.p12', '.pfx', '.sqlite3', '.db', '.log', '.bak', '.sql'))
        or parts[-1].lower() in ('config.json', 'settings.py', 'web.config')
        or any(token in lower for token in ('credentials', 'secrets', 'passwords', 'id_rsa')))


@sensitive_variables()
def archive(kind):
    sink = Sink()
    seen = set()
    total = 0
    with zipfile.ZipFile(sink, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        with closing(sequence(kind)) as entries:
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
                            size += len(block)
                            total += len(block)
                            if total > MAX_BYTES or time.monotonic() - sink.start > MAX_SEGUNDOS:
                                raise ValueError
                            entry.write(block)
                            yield from sink.drain()
                    if not size and name.startswith('database/'):
                        raise ValueError
                    yield from sink.drain()
        if not seen or (kind in ('db','full') and 'database/database.sql' not in seen):
            raise ValueError
    yield from sink.drain()


@sensitive_variables()
def transfer(user, filename, kind):
    digest = hashlib.sha256()
    chain = b''
    pending = bytearray()
    sent = False
    try:
        record(user, filename, 'descargando', kind)
        with closing(archive(kind)) as blocks:
            for block in blocks:
                digest.update(block)
                pending.extend(block)
                while len(pending) >= CHUNK:
                    chain = hashlib.sha256(chain + pending[:CHUNK]).digest()
                    del pending[:CHUNK]
                yield block
        if pending:
            chain = hashlib.sha256(chain + pending).digest()
        record(user, filename, 'enviada', digest.hexdigest() + ':' + chain.hex())
        sent = True
    finally:
        if not sent:
            record(user, filename, 'interrumpida', kind)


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
    if not authenticate(request):
        return fail('No se pudo confirmar tu contraseña o hay demasiados intentos.')
    filename = 'web_' + ref + '.zip'
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        if records(request, ref).exists():
            return fail('Esta solicitud ya fue utilizada.')
        recent = RegistroBackup.objects.filter(actor=request.user, accion='web_preparando',
                    fecha__gte=timezone.now()-timedelta(seconds=MAX_SEGUNDOS+60))
        if recent.filter(fecha__gte=timezone.now()-timedelta(minutes=5)).count() >= 4:
            return fail('Límite de descargas. Intenta en unos minutos.')
        for old in recent:
            if RegistroBackup.objects.filter(actor=request.user, archivo=old.archivo).order_by('-pk').first().accion in ('web_preparando','web_descargando'):
                return fail('Ya hay una transferencia en curso.')
        record(request.user, filename, 'preparando', kind)
    blocks = transfer(request.user, filename, kind)
    try:
        first = next(blocks)
    except Exception:
        return fail('No se pudo iniciar la transferencia. Revisa los archivos, el motor y los permisos de exportación.')

    class Body:
        def __iter__(self):
            with closing(blocks):
                yield first
                yield from blocks

        def close(self):
            blocks.close()

    response = StreamingHttpResponse(Body(), content_type='application/zip')
    response['Content-Disposition'] = f'attachment; filename="dogger_{kind}_{ref[:12]}.zip"'
    response['X-Accel-Buffering'] = 'no'
    response['Content-Encoding'] = 'identity'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store, no-transform'
    return response
