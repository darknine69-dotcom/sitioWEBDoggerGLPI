#!/usr/bin/env python3
"""Instala el parche incremental en el directorio actual, sin migrar datos."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime
from zipfile import ZipFile

ARCHIVO = "actualizacion_asignacion_automatica.zip"
SHA256 = "a5ed8a96ea864fb6a68dc84fccfbae41864bb342a795fb6a78c3a25f4e80c7ee"
ARCHIVOS = frozenset({
    "apps/tickets/views_autoasignacion.py",
    "apps/tickets/test_configuracion_autoasignacion.py",
    "templates/accounts/ajustes.html",
    "templates/tickets/configuracion_autoasignacion.html",
    "apps/accounts/views.py",
    "apps/accounts/urls.py",
    "apps/accounts/test_superusuarios_django.py",
    "static/css/ajustes-perfil.css",
})
ARCHIVOS_NUEVOS = frozenset({"apps/accounts/test_superusuarios_django.py"})


def main():
    raiz = Path.cwd().resolve()
    zip_path = Path(__file__).resolve().with_name(ARCHIVO)
    if not (raiz / "manage.py").is_file():
        raise RuntimeError("Ejecuta el instalador desde la carpeta del proyecto que contiene manage.py.")
    if not zip_path.is_file() or hashlib.sha256(zip_path.read_bytes()).hexdigest() != SHA256:
        raise RuntimeError("No se encuentra el ZIP esperado o no coincide su SHA-256.")
    with ZipFile(zip_path) as paquete:
        entradas = paquete.infolist()
        nombres = [entrada.filename for entrada in entradas]
        if len(nombres) != len(set(nombres)) or set(nombres) != ARCHIVOS:
            raise RuntimeError("El contenido del ZIP no coincide con el manifiesto esperado.")
        datos = {}
        for entrada in entradas:
            ruta = PurePosixPath(entrada.filename)
            if ruta.is_absolute() or ".." in ruta.parts or stat.S_ISLNK(entrada.external_attr >> 16):
                raise RuntimeError("El ZIP contiene una ruta no permitida.")
            destino = raiz.joinpath(*ruta.parts)
            if destino.is_symlink() or raiz not in destino.resolve().parents or not destino.parent.is_dir():
                raise RuntimeError(f"Archivo de destino ausente o inseguro: {entrada.filename}")
            if not destino.is_file() and (entrada.filename not in ARCHIVOS_NUEVOS or destino.exists()):
                raise RuntimeError(f"Archivo de destino ausente o inseguro: {entrada.filename}")
            datos[entrada.filename] = paquete.read(entrada)

    backup = raiz / ("respaldo_asignacion_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    backup.mkdir(mode=0o700)
    existentes = {nombre for nombre in ARCHIVOS if (raiz / nombre).is_file()}
    for nombre in sorted(existentes):
        origen = raiz / nombre
        copia = backup / nombre
        copia.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origen, copia)
    print(f"Respaldo creado: {backup}", flush=True)

    modificados = []
    try:
        for nombre in sorted(ARCHIVOS):
            destino = raiz / nombre
            fd, temporal = tempfile.mkstemp(prefix=".dogger_parche_", dir=destino.parent)
            try:
                with os.fdopen(fd, "wb") as salida:
                    salida.write(datos[nombre])
                if nombre in existentes:
                    shutil.copymode(destino, temporal)
                else:
                    os.chmod(temporal, 0o644)
                os.replace(temporal, destino)
                modificados.append(nombre)
            finally:
                if os.path.exists(temporal):
                    os.unlink(temporal)
        entorno = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "manage.py", "check", "--noinput"], cwd=raiz, env=entorno, check=True)
    except Exception:
        errores = []
        for nombre in reversed(modificados):
            try:
                if nombre in existentes:
                    shutil.copy2(backup / nombre, raiz / nombre)
                else:
                    (raiz / nombre).unlink()
            except OSError as exc:
                errores.append(f"{nombre}: {exc}")
        if errores:
            print("No se pudieron restaurar algunos archivos; usa el respaldo:", *errores, sep="\n", file=sys.stderr)
        else:
            print("Instalación cancelada; archivos restaurados desde el respaldo.", file=sys.stderr)
        raise
    print("Actualización instalada y validación Django completada. No se ejecutaron migraciones.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
