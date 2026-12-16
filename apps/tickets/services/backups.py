"""Generación y verificación de archivos de respaldo; sin restaurar producción."""
import hashlib
import hmac
import base64
from contextlib import closing
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath

import django
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


FORMATO = 2
MAX_BYTES = 2 * 1024**3
MAX_SEGUNDOS = 1800
EXCLUIR = {'.git', '.venv', 'venv', '__pycache__', 'node_modules', 'staticfiles', 'media', 'logs', 'backups', '.pytest_cache', '.mypy_cache', '.vscode', '.idea'}
SECRETOS = ('.env', '.pem', '.key', '.p12', '.pfx', '.sqlite', '.sqlite3', '.db', '.log', '.zip')


class BackupError(Exception):
    pass


def _clave():
    try:
        from apps.tickets.backup_config import configuracion, clave_bytes
        return clave_bytes(configuracion()[0]['DOGGER_BACKUP_KEY'])
    except ValueError:
        raise BackupError('Configura DOGGER_BACKUP_KEY con una clave externa de 32 bytes codificada en base64.')


def _cifrar_base(origen, destino, clave):
    inicio = time.monotonic()
    nonce = os.urandom(12)
    cifrador = Cipher(algorithms.AES(clave), modes.GCM(nonce)).encryptor()
    cifrador.authenticate_additional_data(b'dogger-backup-db-v1')
    with origen.open('rb') as entrada, destino.open('xb') as salida:
        salida.write(b'DGB1' + nonce)
        for bloque in iter(lambda: entrada.read(1024 * 1024), b''):
            if time.monotonic() - inicio > MAX_SEGUNDOS:
                raise BackupError('El cifrado excedió el tiempo permitido.')
            salida.write(cifrador.update(bloque))
        salida.write(cifrador.finalize())
        salida.write(cifrador.tag)
    origen.unlink()


def descifrar_base(origen, salida, clave):
    """Descifra y autentica una base, sin cargarla completa en memoria."""
    inicio = time.monotonic()
    total = origen.seek(0, os.SEEK_END)
    if total < 32:
        raise BackupError('Base cifrada inválida.')
    origen.seek(0)
    cabecera = origen.read(16)
    if cabecera[:4] != b'DGB1':
        raise BackupError('Formato de cifrado desconocido.')
    origen.seek(-16, os.SEEK_END)
    etiqueta = origen.read(16)
    origen.seek(16)
    descifrador = Cipher(algorithms.AES(clave), modes.GCM(cabecera[4:], etiqueta)).decryptor()
    descifrador.authenticate_additional_data(b'dogger-backup-db-v1')
    restante = total - 32
    while restante:
        if time.monotonic() - inicio > MAX_SEGUNDOS:
            raise BackupError('El descifrado excedió el tiempo permitido.')
        bloque = origen.read(min(restante, 1024 * 1024))
        if not bloque:
            raise BackupError('Base cifrada incompleta.')
        restante -= len(bloque)
        salida.write(descifrador.update(bloque))
    try:
        salida.write(descifrador.finalize())
    except Exception as exc:
        raise BackupError('La clave es incorrecta o la base cifrada fue alterada.') from exc


def directorio_privado():
    from apps.tickets.backup_config import diagnostico
    estado = diagnostico()
    if estado['directorio_estado'] != 'disponible':
        raise BackupError('Almacenamiento privado: ' + estado['directorio_estado'] + '.')
    return estado['carpeta']


def _archivos(base, fuente=False, estricto=False):
    base = Path(base)
    if not base.is_dir() or base.is_symlink():
        return
    def error(exc):
        raise exc
    for ruta, carpetas, archivos in os.walk(base, followlinks=False, onerror=error if estricto else None):
        raiz = Path(ruta)
        if estricto and fuente and raiz == base:
            carpetas[:] = [c for c in carpetas if c in {'apps', 'config', 'templates', 'static', 'scripts', 'docs'}]
        carpetas[:] = [c for c in carpetas if c not in EXCLUIR and not (raiz / c).is_symlink()]
        for nombre in sorted(archivos):
            archivo = raiz / nombre
            if archivo.is_symlink() or not archivo.is_file():
                continue
            if nombre.lower().startswith('.env') or nombre.lower().endswith(('.pem', '.key', '.p12', '.pfx')):
                continue
            if fuente and (nombre.lower().startswith('.env') or nombre.lower().endswith(SECRETOS)):
                continue
            if fuente:
                relativa = archivo.relative_to(base)
                permitidos = {'apps', 'config', 'templates', 'static', 'scripts', 'docs'}
                archivos_raiz = {'manage.py', 'passenger_wsgi.py', 'requirements.txt', 'Procfile', 'README.md', 'MANUAL.md'}
                if len(relativa.parts) == 1 and nombre not in archivos_raiz:
                    continue
                if len(relativa.parts) > 1 and relativa.parts[0] not in permitidos:
                    continue
                if relativa.parts[0] == 'docs' and archivo.suffix.lower() not in {'.md', '.pdf', '.docx'}:
                    continue
                if any(token in nombre.lower() for token in ('credential', 'credencial', 'secret', 'token', 'password')):
                    continue
                for protegida in (settings.MEDIA_ROOT, settings.STATIC_ROOT):
                    if protegida and (archivo.resolve() == Path(protegida).resolve() or Path(protegida).resolve() in archivo.resolve().parents):
                        break
                else:
                    yield archivo, relativa.as_posix()
                continue
            yield archivo, archivo.relative_to(base).as_posix()


def _base_datos(destino):
    engine = connection.vendor
    modo = os.environ.get('DOGGER_BACKUP_DB_MODE', 'nativo').lower()
    if modo not in {'nativo', 'logico'}:
        raise BackupError('Modo de backup de base de datos inválido.')
    if modo == 'logico':
        archivo = destino / 'django-fixtures.json'
        with archivo.open('w', encoding='utf-8') as salida:
            call_command('dumpdata', database='default', stdout=salida, verbosity=0, all=True)
        return archivo, 'django_dumpdata_logico_no_nativo'
    if engine == 'sqlite':
        connection.ensure_connection()
        archivo = destino / 'database.sqlite3'
        # La API nativa de SQLite produce una instantánea consistente.
        with closing(sqlite3.connect(str(archivo))) as db_destino:
            connection.connection.backup(db_destino)
        return archivo, 'sqlite_nativo'
    if engine == 'mysql':
        ejecutable = shutil.which('mariadb-dump') or shutil.which('mysqldump')
        if ejecutable:
            cfg = connection.settings_dict
            archivo = destino / 'database.sql'
            defaults = destino / 'mysql.cnf'
            def valor(texto):
                return str(texto or '').replace('\\', '\\\\').replace('"', '\\"').replace('\n', '')
            with defaults.open('x', encoding='utf-8') as f:
                os.chmod(defaults, 0o600)
                f.write('[client]\nuser="%s"\npassword="%s"\nhost="%s"\nport="%s"\n' % tuple(valor(cfg.get(k)) for k in ('USER', 'PASSWORD', 'HOST', 'PORT')))
            try:
                with archivo.open('wb') as salida:
                    result = subprocess.run([ejecutable, '--defaults-extra-file=' + str(defaults), '--single-transaction', '--quick', '--routines', '--triggers', '--events', '--databases', str(cfg['NAME'])], stdout=salida, stderr=subprocess.PIPE, timeout=MAX_SEGUNDOS, check=False)
                if result.returncode:
                    detalle = result.stderr.lower()
                    if b'access denied' in detalle or b'permission denied' in detalle or b'privilege' in detalle:
                        raise BackupError('El volcado MySQL fue rechazado por permisos; consulta con el proveedor los permisos de lectura, rutinas y eventos.')
                    if b'unknown option' in detalle or b'unknown variable' in detalle:
                        raise BackupError('La herramienta de volcado no admite una de las opciones requeridas; revisa su versión con el proveedor.')
                    raise BackupError('El volcado nativo de MySQL falló; comprueba permisos, conexión y herramientas.')
            finally:
                defaults.unlink(missing_ok=True)
            return archivo, 'mysql_dump_single_transaction'
        raise BackupError('No se encontró mysqldump ni mariadb-dump; instala la herramienta o selecciona explícitamente el modo lógico.')
    if engine == 'microsoft':
        configurada = os.environ.get('DOGGER_SQLSERVER_BACKUP_DIR', '').strip()
        if not configurada:
            raise BackupError('Configura una carpeta privada compartida accesible por SQL Server y la aplicación para el backup nativo.')
        carpeta = Path(configurada)
        if not carpeta.is_absolute() or not carpeta.is_dir() or carpeta.is_symlink():
            raise BackupError('La carpeta de backup nativo de SQL Server no es válida.')
        if carpeta.resolve() != directorio_privado().resolve():
            raise BackupError('La carpeta nativa debe coincidir con el almacenamiento privado configurado.')
        archivo_servidor = carpeta / ('dogger_sql_' + uuid.uuid4().hex + '.bak')
        nombre_db = connection.ops.quote_name(connection.settings_dict['NAME'])
        try:
            with connection.cursor() as cursor:
                cursor.execute('BACKUP DATABASE ' + nombre_db + ' TO DISK = %s WITH CHECKSUM, INIT', [str(archivo_servidor)])
                cursor.execute('RESTORE VERIFYONLY FROM DISK = %s WITH CHECKSUM', [str(archivo_servidor)])
            if archivo_servidor.is_symlink() or not archivo_servidor.is_file():
                raise BackupError('SQL Server no produjo un archivo accesible en la carpeta compartida.')
            archivo = destino / 'database.bak'
            shutil.copyfile(archivo_servidor, archivo)
            return archivo, 'sqlserver_backup_checksum_verifyonly'
        except BackupError:
            raise
        except Exception as exc:
            raise BackupError('Falló el backup nativo o RESTORE VERIFYONLY; revisa permisos y carpeta compartida de SQL Server.') from exc
        finally:
            if archivo_servidor.exists() and not archivo_servidor.is_symlink():
                archivo_servidor.unlink()
    # Alternativa lógica portátil: no incluye objetos, permisos ni estructuras
    # ajenas a los modelos Django y no equivale a un backup nativo del motor.
    raise BackupError('El motor no dispone de un respaldo nativo compatible; selecciona explícitamente el modo lógico.')


def _firma_manifest(manifest, clave):
    datos = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    derivada = hmac.new(clave, b'dogger-manifest-v2', hashlib.sha256).digest()
    return hmac.new(derivada, datos, hashlib.sha256).hexdigest()


def verificar_backup(path):
    inicio = time.monotonic()
    with zipfile.ZipFile(path) as z:
        nombres = z.namelist()
        if len(nombres) != len(set(nombres)) or 'manifest.json' not in nombres:
            raise BackupError('El manifiesto no existe o hay nombres duplicados.')
        total = 0
        for info in z.infolist():
            partes = PurePosixPath(info.filename)
            if partes.is_absolute() or '..' in partes.parts or '\\' in info.filename or ':' in info.filename or info.filename.startswith('/'):
                raise BackupError('La copia contiene una ruta no permitida.')
            total += info.file_size
            if total > MAX_BYTES:
                raise BackupError('La copia supera el tamaño de extracción permitido.')
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise BackupError('La copia contiene un enlace simbólico.')
        if z.getinfo('manifest.json').file_size > 5 * 1024**2:
            raise BackupError('El manifiesto es demasiado grande.')
        manifest = json.loads(z.read('manifest.json'))
        if manifest.get('formato') not in (1, FORMATO) or not isinstance(manifest.get('archivos'), list):
            raise BackupError('Manifiesto inválido o formato no compatible.')
        firma = manifest.get('firma_hmac_sha256')
        if manifest.get('formato') == FORMATO and manifest.get('tipo') in ('db', 'full') and not firma:
            raise BackupError('El manifiesto carece de firma de autenticación.')
        if firma:
            firmado = dict(manifest)
            firmado.pop('firma_hmac_sha256')
            if not hmac.compare_digest(firma, _firma_manifest(firmado, _clave())):
                raise BackupError('La autenticación del manifiesto falló.')
        esperados = {e['ruta']: e for e in manifest['archivos']}
        if len(esperados) != len(manifest['archivos']) or set(nombres) != set(esperados) | {'manifest.json'}:
            raise BackupError('El inventario no coincide con el contenido.')
        for ruta, entrada in esperados.items():
            digest = hashlib.sha256()
            with z.open(ruta) as f:
                for bloque in iter(lambda: f.read(1024 * 1024), b''):
                    if time.monotonic() - inicio > MAX_SEGUNDOS:
                        raise BackupError('La verificación excedió el tiempo permitido.')
                    digest.update(bloque)
            if digest.hexdigest() != entrada['sha256'] or z.getinfo(ruta).file_size != entrada['tamano']:
                raise BackupError('La verificación de integridad falló.')
            if ruta.startswith('database/') and ruta.endswith('.aesgcm'):
                with z.open(ruta) as entrada_cifrada, open(os.devnull, 'wb') as descartado:
                    descifrar_base(entrada_cifrada, descartado, _clave())
        return manifest


def exportar_backup_descifrado(path, salida):
    """Genera un ZIP legible sin modificar el original cifrado verificado."""
    manifest = verificar_backup(path)
    inventario = []

    class Contador:
        def __init__(self, destino):
            self.destino = destino
            self.digest = hashlib.sha256()
            self.tamano = 0

        def write(self, bloque):
            self.digest.update(bloque)
            self.tamano += len(bloque)
            return self.destino.write(bloque)

    with zipfile.ZipFile(path) as original, zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as nuevo:
        nombres = set()
        for entrada in manifest['archivos']:
            ruta = entrada['ruta']
            cifrada = ruta.startswith('database/') and ruta.endswith('.aesgcm')
            destino = ruta.removesuffix('.aesgcm') if cifrada else ruta
            if destino in nombres or destino == 'manifest.json':
                raise BackupError('El archivo descifrado produciría nombres duplicados.')
            nombres.add(destino)
            with original.open(ruta) as origen, nuevo.open(destino, 'w', force_zip64=True) as archivo:
                contador = Contador(archivo)
                if cifrada:
                    descifrar_base(origen, contador, _clave())
                else:
                    shutil.copyfileobj(origen, contador, length=1024 * 1024)
                inventario.append({'ruta': destino, 'tamano': contador.tamano, 'sha256': contador.digest.hexdigest()})
        manifest = dict(manifest)
        manifest.pop('firma_hmac_sha256', None)
        manifest.update({'formato': 1, 'archivos': inventario, 'cifrado_base': None,
                         'verificacion': 'Exportación descifrada con SHA-256; manifiesto sin firma de autenticidad.',
                         'exportacion_descifrada': True})
        nuevo.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    salida.seek(0)


def generar_backup(tipo, responsable='', nombre='', descripcion='', verificar_etapa=None):
    if tipo not in {'db', 'media', 'source', 'full'}:
        raise BackupError('Tipo de copia inválido.')
    carpeta = directorio_privado()
    if shutil.disk_usage(carpeta).free < 100 * 1024**2:
        raise BackupError('No hay espacio libre suficiente para iniciar la copia.')
    inicio = time.monotonic()
    identidad = uuid.uuid4().hex
    archivo_final = f'dogger_{tipo}_{timezone.localtime():%Y%m%d_%H%M%S}_{identidad[:8]}.zip'
    with tempfile.TemporaryDirectory(prefix='.dogger_tmp_', dir=carpeta) as temporal:
        os.chmod(temporal, 0o700)
        tmp = Path(temporal)
        temporal_zip = tmp / 'backup.zip'
        archivos = []
        metodo = None
        con_db = tipo in {'db', 'full'}
        con_media = tipo in {'media', 'full'}
        con_source = tipo in {'source', 'full'}
        sources = []
        if con_db:
            clave = _clave()
            dbfile, metodo = _base_datos(tmp)
            cifrado = tmp / (dbfile.name + '.aesgcm')
            _cifrar_base(dbfile, cifrado, clave)
            sources.append((cifrado, 'database/' + cifrado.name))
        if con_media:
            sources.extend((p, 'media/' + n) for p, n in _archivos(settings.MEDIA_ROOT))
        if con_source:
            sources.extend((p, 'project/' + n) for p, n in _archivos(settings.BASE_DIR, fuente=True))
        total = 0
        with zipfile.ZipFile(temporal_zip, 'x', zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for origen, destino in sources:
                if time.monotonic() - inicio > MAX_SEGUNDOS:
                    raise BackupError('La copia excedió el tiempo permitido.')
                size = origen.stat().st_size
                total += size
                if total > MAX_BYTES or shutil.disk_usage(carpeta).free < 32 * 1024**2:
                    raise BackupError('La copia supera el límite o no hay espacio suficiente.')
                h = hashlib.sha256()
                with origen.open('rb') as entrada, z.open(destino, 'w', force_zip64=True) as salida:
                    for bloque in iter(lambda: entrada.read(1024 * 1024), b''):
                        if time.monotonic() - inicio > MAX_SEGUNDOS:
                            raise BackupError('La copia excedió el tiempo permitido.')
                        h.update(bloque)
                        salida.write(bloque)
                archivos.append({'ruta': destino, 'tamano': size, 'sha256': h.hexdigest()})
            if tipo == 'full':
                materiales = {'RECUPERACION.txt': 'Verifique la copia antes de restaurar. La base está cifrada con una clave externa. Use únicamente un entorno aislado y consulte la guía de recuperación de Dogger. Nunca restaure automáticamente sobre producción.\n', 'env.example': 'DJANGO_SECRET_KEY=CONFIGURAR_FUERA_DEL_BACKUP\nDOGGER_BACKUP_DIR=CONFIGURAR_RUTA_PRIVADA\nDOGGER_BACKUP_KEY=CONFIGURAR_CLAVE_EXTERNA\n'}
                for ruta, texto in materiales.items():
                    contenido = texto.encode('utf-8')
                    z.writestr(ruta, contenido)
                    archivos.append({'ruta': ruta, 'tamano': len(contenido), 'sha256': hashlib.sha256(contenido).hexdigest()})
            try:
                commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=settings.BASE_DIR, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=3, check=True).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                commit = ''
            from django.db.migrations.executor import MigrationExecutor
            executor = MigrationExecutor(connection)
            pendientes = executor.migration_plan(executor.loader.graph.leaf_nodes())
            migraciones = sorted(f'{app}:{nombre}' for app, nombre in executor.loader.applied_migrations if app in {'tickets', 'accounts', 'programador', 'notificaciones'})
            version_motor = ''
            try:
                consulta = {'sqlite': 'SELECT sqlite_version()', 'mysql': 'SELECT VERSION()', 'microsoft': 'SELECT @@VERSION'}.get(connection.vendor)
                if consulta:
                    with connection.cursor() as cursor:
                        cursor.execute(consulta)
                        version_motor = str(cursor.fetchone()[0])[:200]
            except Exception:
                version_motor = 'No disponible'
            manifest = {'formato': FORMATO, 'id': identidad, 'creado': timezone.now().isoformat(), 'tipo': tipo, 'nombre': nombre, 'descripcion': descripcion, 'responsable': responsable, 'django': django.get_version(), 'git': commit, 'motor': connection.vendor, 'version_motor': version_motor, 'migraciones_pendientes': len(pendientes), 'migraciones_aplicadas': migraciones, 'metodo_base_datos': metodo, 'cifrado_base': 'AES-256-GCM' if con_db else None, 'archivos': archivos, 'limitaciones': 'dumpdata no incluye todos los objetos del motor ni garantiza consistencia entre tablas' if metodo == 'django_dumpdata_logico_no_nativo' else '', 'verificacion': 'sha256 y autenticación AES-GCM si aplica'}
            manifest.update({'clase_base_datos': ('logica' if metodo == 'django_dumpdata_logico_no_nativo' else 'nativa') if con_db else None, 'duracion_segundos': round(time.monotonic() - inicio, 3), 'metodo_consistencia': {'sqlite_nativo': 'SQLite backup API', 'mysql_dump_single_transaction': 'single-transaction; solo tablas transaccionales', 'sqlserver_backup_checksum_verifyonly': 'BACKUP DATABASE WITH CHECKSUM y RESTORE VERIFYONLY', 'django_dumpdata_logico_no_nativo': 'sin instantánea consistente entre tablas'}.get(metodo), 'identificador_clave': os.environ.get('DOGGER_BACKUP_KEY_ID', 'no configurado') if con_db else None, 'restauracion_prueba': 'no realizada', 'resultado_verificacion': 'pendiente al escribir el manifiesto'})
            if con_db:
                manifest['firma_hmac_sha256'] = _firma_manifest(manifest, clave)
            z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        if verificar_etapa:
            verificar_etapa()
        verificar_backup(temporal_zip)
        sha = hashlib.sha256()
        with temporal_zip.open('rb') as f:
            for bloque in iter(lambda: f.read(1024 * 1024), b''):
                sha.update(bloque)
        destino = carpeta / archivo_final
        os.chmod(temporal_zip, 0o600)
        os.replace(temporal_zip, destino)
        return archivo_final, destino.stat().st_size, sha.hexdigest()
