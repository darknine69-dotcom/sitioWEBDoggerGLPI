"""Configuración de backups compartida por Django web y comandos, sin secretos en logs."""
import base64
import binascii
import os
import stat
import tempfile
from pathlib import Path

from django.conf import settings
from dotenv import dotenv_values

NOMBRES = ('DOGGER_BACKUP_DIR', 'DOGGER_BACKUP_KEY')


def configuracion(nombres=NOMBRES):
    """El entorno prevalece; como alternativa se usa un archivo privado externo."""
    resultado = {nombre: os.environ.get(nombre, '') for nombre in nombres}
    presentes = {nombre: bool(resultado[nombre]) for nombre in nombres}
    fuente_archivo = 'no disponible'
    archivo = Path.home() / '.dogger' / 'backups.env'
    if not all(presentes.values()):
        try:
            directorio = archivo.parent
            if archivo.is_symlink() or directorio.is_symlink():
                raise PermissionError
            metadatos, padre = archivo.stat(), directorio.stat()
            if not stat.S_ISREG(metadatos.st_mode) or not stat.S_ISDIR(padre.st_mode):
                raise PermissionError
            if os.name != 'nt' and (metadatos.st_uid != os.geteuid() or padre.st_uid != os.geteuid() or metadatos.st_mode & 0o077 or padre.st_mode & 0o077):
                raise PermissionError
            alternativos = dotenv_values(archivo, interpolate=False, encoding='utf-8')
            for nombre in nombres:
                if not resultado[nombre] and alternativos.get(nombre):
                    resultado[nombre] = alternativos[nombre]
            fuente_archivo = 'disponible'
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            fuente_archivo = 'rechazado por permisos o formato'
    return resultado, presentes, fuente_archivo


def clave_bytes(valor):
    try:
        valor = valor.strip()
        clave = base64.b64decode(valor.encode('ascii'), altchars=b'-_', validate=True)
        if len(clave) != 32:
            raise ValueError
        return clave
    except (ValueError, UnicodeError, binascii.Error, AttributeError):
        raise ValueError('Clave ausente o inválida') from None


def diagnostico(probar_escritura=True):
    valores, entorno, archivo = configuracion()
    ruta = valores['DOGGER_BACKUP_DIR'].strip()
    estado = 'ausente'
    carpeta = None
    lectura = escritura = False
    if ruta:
        try:
            candidata = Path(ruta).expanduser()
            if not candidata.is_absolute():
                estado = 'ruta no absoluta'
            elif not stat.S_ISDIR(candidata.stat().st_mode):
                estado = 'no es un directorio'
            else:
                real = candidata.resolve(strict=True)
                protegidas = [Path(p).resolve() for p in (settings.BASE_DIR, settings.MEDIA_ROOT, settings.STATIC_ROOT) if p]
                if any(p.lower() in {'public_html', 'www', 'htdocs'} for p in real.parts) or any(real == p or p in real.parents for p in protegidas):
                    estado = 'ruta pública o dentro del proyecto'
                elif os.name != 'nt' and real.stat().st_mode & 0o077:
                    estado = 'permisos demasiado amplios'
                else:
                    carpeta = real
                    with os.scandir(real) as entradas:
                        next(entradas, None)
                    lectura = True
                    if probar_escritura:
                        with tempfile.TemporaryFile(dir=real):
                            pass
                        escritura = True
                    else:
                        escritura = os.access(real, os.W_OK | os.X_OK)
                    estado = 'disponible' if escritura else 'sin permiso de escritura'
        except FileNotFoundError:
            estado = 'directorio inexistente'
        except PermissionError:
            estado = 'sin permiso de escritura' if lectura else 'sin permiso de lectura'
        except OSError:
            estado = 'no accesible'
    try:
        clave_bytes(valores['DOGGER_BACKUP_KEY'])
        clave_estado = 'válida'
    except ValueError:
        clave_estado = 'inválida' if valores['DOGGER_BACKUP_KEY'] else 'ausente'
    return {'entorno_directorio': entorno['DOGGER_BACKUP_DIR'], 'entorno_clave': entorno['DOGGER_BACKUP_KEY'],
            'directorio_presente': bool(ruta), 'clave_presente': bool(valores['DOGGER_BACKUP_KEY']),
            'archivo_privado': archivo, 'directorio_estado': estado, 'lectura': lectura, 'escritura': escritura,
            'clave_estado': clave_estado, 'carpeta': carpeta, 'valido': estado == 'disponible' and clave_estado == 'válida'}
