#!/usr/bin/env python3
"""Instala el paquete visual sin migraciones ni cambios de configuración."""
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

ZIP = "actualizacion_modo_claro.zip"
SHA256 = "3509385ae4e5c184a20332f6ab54b22c220e927a75f2f426f08f947f64efafc0"
ARCHIVOS = frozenset({"templates/base.html", "templates/tickets/lista.html", "templates/tickets/categorias.html", "static/css/contraste-roles-claro.css", "static/js/panel-dash.js"})
NUEVOS = frozenset({"static/css/contraste-roles-claro.css"})
VISTA_PAGINACION = "apps/tickets/views.py"
CAMBIOS_PAGINACION = (
    (b'PER_PAGE_OPCIONES = {6, 5, 9, 10, 20, 50, 0}', b'PER_PAGE_OPCIONES = {6, 5, 9, 10, 15, 20, 50, 0}'),
    (b'if q or sv in ("vencen-hoy", "vencidas"):', b'if (q or sv in ("vencen-hoy", "vencidas")) and "per_page" not in request.GET:'),
)


def main():
    raiz = Path.cwd().resolve()
    paquete = Path(__file__).resolve().with_name(ZIP)
    if not (raiz / "manage.py").is_file():
        raise RuntimeError("Ejecuta el instalador desde la carpeta que contiene manage.py.")
    if not paquete.is_file() or hashlib.sha256(paquete.read_bytes()).hexdigest() != SHA256:
        raise RuntimeError("ZIP ausente o SHA-256 incorrecto.")
    with ZipFile(paquete) as zip_file:
        entradas = zip_file.infolist()
        nombres = [item.filename for item in entradas]
        if len(nombres) != len(set(nombres)) or set(nombres) != ARCHIVOS:
            raise RuntimeError("El contenido no coincide con el manifiesto.")
        datos = {}
        for item in entradas:
            ruta = PurePosixPath(item.filename)
            destino = raiz.joinpath(*ruta.parts)
            if ruta.is_absolute() or ".." in ruta.parts or stat.S_ISLNK(item.external_attr >> 16):
                raise RuntimeError("Ruta no permitida en el ZIP.")
            if destino.is_symlink() or raiz not in destino.resolve().parents or not destino.parent.is_dir():
                raise RuntimeError("Ruta de destino insegura: " + item.filename)
            if not destino.is_file() and (item.filename not in NUEVOS or destino.exists()):
                raise RuntimeError("Archivo previo ausente: " + item.filename)
            datos[item.filename] = zip_file.read(item)

    vista = raiz / VISTA_PAGINACION
    if not vista.is_file() or vista.is_symlink() or raiz not in vista.resolve().parents:
        raise RuntimeError("No se encontró una vista de paginación segura.")
    contenido_vista = vista.read_bytes()
    for anterior, nuevo in CAMBIOS_PAGINACION:
        if contenido_vista.count(anterior) == 1 and nuevo not in contenido_vista:
            contenido_vista = contenido_vista.replace(anterior, nuevo, 1)
        elif contenido_vista.count(nuevo) != 1 or anterior in contenido_vista:
            raise RuntimeError("La vista de paginación difiere de la versión esperada; no se modificó nada.")
    datos[VISTA_PAGINACION] = contenido_vista

    respaldo = raiz / ("respaldo_modo_claro_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    respaldo.mkdir(mode=0o700)
    existentes = {n for n in datos if (raiz / n).is_file()}
    for nombre in sorted(existentes):
        copia = respaldo / nombre
        copia.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(raiz / nombre, copia)
    print("Respaldo de archivos: " + str(respaldo), flush=True)
    cambiados = []
    try:
        for nombre in sorted(datos):
            destino = raiz / nombre
            fd, temporal = tempfile.mkstemp(prefix=".dogger_visual_", dir=destino.parent)
            try:
                with os.fdopen(fd, "wb") as salida:
                    salida.write(datos[nombre])
                if nombre in existentes:
                    shutil.copymode(destino, temporal)
                else:
                    os.chmod(temporal, 0o644)
                os.replace(temporal, destino)
                cambiados.append(nombre)
            finally:
                if os.path.exists(temporal):
                    os.unlink(temporal)
        entorno = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "manage.py", "check", "--noinput"], cwd=raiz, env=entorno, check=True)
        subprocess.run([sys.executable, "manage.py", "collectstatic", "--noinput"], cwd=raiz, env=entorno, check=True)
    except Exception:
        errores = []
        for nombre in reversed(cambiados):
            try:
                if nombre in existentes:
                    shutil.copy2(respaldo / nombre, raiz / nombre)
                else:
                    (raiz / nombre).unlink()
            except OSError as exc:
                errores.append(f"{nombre}: {exc}")
        print("Se intentó restaurar los archivos del paquete. Respaldo: " + str(respaldo), file=sys.stderr)
        if errores:
            print("Archivos que requieren restauración manual:", *errores, sep="\n", file=sys.stderr)
        print("Si collectstatic comenzó, sus archivos publicados podrían requerir restauración por separado.", file=sys.stderr)
        raise
    print("Actualización visual validada. No se ejecutaron migraciones.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Error: {}".format(exc), file=sys.stderr)
        sys.exit(1)
