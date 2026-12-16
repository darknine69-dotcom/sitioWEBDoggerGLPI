"""Consulta administrativa de copias almacenadas en una carpeta privada."""
import os
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from apps.accounts.seguridad import bloqueado, limpiar, registrar_intento

from .decorators import admin_required
from . import backup_device
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.csrf import csrf_protect
from .backup_stream import disponible, estado_agente
from .models import ProgramaBackup, RegistroBackup, TrabajoBackup

_NOMBRE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,200}\.zip$", re.IGNORECASE)


def _directorio():
    from .backup_config import diagnostico
    resultado = diagnostico(probar_escritura=False)
    return resultado['carpeta'] if resultado['directorio_estado'] == 'disponible' else None


@admin_required
@never_cache
@require_GET
def backups(request):
    from .backup_config import diagnostico
    estado_config = diagnostico()
    clave_configurada = estado_config['clave_estado'] == 'válida'
    carpeta = estado_config['carpeta'] if estado_config['directorio_estado'] == 'disponible' else None
    copias = []
    espacio_libre = None
    if carpeta:
        try:
            espacio_libre = shutil.disk_usage(carpeta).free
        except OSError:
            espacio_libre = None
        try:
            archivos = list(carpeta.iterdir())
        except OSError:
            carpeta = None
            archivos = []
        for archivo in archivos:
            if not _NOMBRE.fullmatch(archivo.name) or archivo.is_symlink() or not archivo.is_file():
                continue
            try:
                datos = archivo.stat()
                copias.append({"nombre": archivo.name, "tamano": datos.st_size, "fecha": datetime.fromtimestamp(datos.st_mtime, tz=timezone.get_current_timezone())})
            except OSError:
                continue
        copias.sort(key=lambda copia: copia["fecha"], reverse=True)
    trabajos = TrabajoBackup.objects.all()
    tipo = request.GET.get('tipo', '')
    estado = request.GET.get('estado', '')
    q = request.GET.get('q', '').strip()[:100]
    from django.utils.dateparse import parse_date
    try:
        desde = parse_date(request.GET.get('desde', ''))
        hasta = parse_date(request.GET.get('hasta', ''))
    except ValueError:
        desde, hasta = None, None
    orden = request.GET.get('orden', 'recientes')
    if tipo in dict(TrabajoBackup.TIPO):
        trabajos = trabajos.filter(tipo=tipo)
    if estado in dict(TrabajoBackup.ESTADO):
        trabajos = trabajos.filter(estado=estado)
    if q:
        from django.db.models import Q
        trabajos = trabajos.filter(Q(nombre__icontains=q) | Q(archivo__icontains=q))
    if desde:
        trabajos = trabajos.filter(creado__date__gte=desde)
    if hasta:
        trabajos = trabajos.filter(creado__date__lte=hasta)
    trabajos = trabajos.order_by('creado', 'pk') if orden == 'antiguos' else trabajos.order_by('-creado', '-pk')
    programas = list(ProgramaBackup.objects.all().order_by('tipo'))
    ahora = timezone.localtime()
    for programa in programas:
        programa.ultimo_trabajo = TrabajoBackup.objects.filter(destino=programa.destino, tipo=programa.tipo, origen='automatico', operacion='generar').first()
        programa.proxima = None
        programa.pendiente_cron = False
        if not programa.habilitado:
            continue
        for dias in range(367):
            fecha = ahora.date() + timedelta(days=dias)
            coincide = programa.frecuencia == 'diaria' or (programa.frecuencia == 'semanal' and fecha.weekday() == programa.dia_semana) or (programa.frecuencia == 'mensual' and fecha.day == programa.dia_mes)
            if not coincide:
                continue
            instante = timezone.make_aware(datetime.combine(fecha, programa.hora), timezone.get_current_timezone())
            if dias == 0 and instante <= ahora and programa.ultima_programacion != fecha:
                programa.proxima, programa.pendiente_cron = instante, True
                break
            if instante > ahora:
                programa.proxima = instante
                break
    config = {p.tipo: {'destino': p.destino, 'frecuencia': p.frecuencia, 'hora': p.hora.strftime('%H:%M'), 'dia_semana': p.dia_semana, 'dia_mes': p.dia_mes, 'retencion': p.retencion, 'habilitado': p.habilitado, 'notificar_exito': p.notificar_exito, 'notificar_error': p.notificar_error} for p in programas}
    agente, mensaje_agente = estado_agente(request)
    return render(request, "tickets/backups.html", {"transferencia": backup_device.issue(request) if request.is_secure() else "", "agente": agente, "mensaje_agente": mensaje_agente, "copias": copias, "espacio_usado": sum(c['tamano'] for c in copias), "espacio_libre": espacio_libre, "backups_configurado": carpeta is not None, "clave_configurada": clave_configurada, "configuracion_valida": carpeta is not None and clave_configurada and estado_config['valido'], "diagnostico_backup": estado_config, "trabajos": Paginator(trabajos, 20).get_page(request.GET.get('page')), "tipos": TrabajoBackup.TIPO, "estados": TrabajoBackup.ESTADO, "programas": programas, "programas_config": config, "automatico_activo": any(p.habilitado for p in programas), "ultimo": TrabajoBackup.objects.filter(estado='completado', operacion='generar').first(), "q": q, "tipo_actual": tipo, "estado_actual": estado, "desde": desde, "hasta": hasta, "orden": orden})


def _autenticar(request):
    identidad = f'backup:{request.user.pk}'
    if bloqueado('backup', identidad):
        RegistroBackup.objects.create(accion='reauth_bloqueada', actor=request.user, actor_nombre=request.user.nombre or request.user.email)
        return False
    if not request.user.check_password(request.POST.get('password', '')):
        registrar_intento('backup', identidad)
        RegistroBackup.objects.create(accion='reauth_fallida', actor=request.user, actor_nombre=request.user.nombre or request.user.email)
        return False
    limpiar('backup', identidad)
    return True


def _registrar(request, accion, archivo='', detalle=''):
    RegistroBackup.objects.create(accion=accion, archivo=archivo, actor=request.user, actor_nombre=request.user.nombre or request.user.email, detalle=detalle)


@admin_required
@require_POST
@never_cache
@sensitive_post_parameters()
@csrf_protect
def crear_backup(request):
    if request.POST.get('destino') == 'dispositivo':
        if not request.is_secure() or not request.session.session_key:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        if request.POST.get('consulta') == '1':
            return backup_device.status(request)
        return backup_device.download(request, _autenticar)
    from .services.backups import BackupError, _clave
    from .backup_config import diagnostico
    if not _autenticar(request):
        messages.error(request, 'No se pudo confirmar tu contraseña o hay demasiados intentos.')
    elif request.POST.get('destino') == 'windows' and request.POST.get('zip_protegido') != '1' and request.POST.get('acepto_sin_cifrar') != '1':
        messages.error(request, 'Confirma el riesgo antes de generar un ZIP sin contraseña.')
    elif request.POST.get('zip_protegido') and request.POST.get('destino') != 'windows':
        messages.error(request, 'La protección ZIP requiere el agente Windows.')
    elif request.POST.get('destino', 'hosting') not in (['hosting', 'windows'] if disponible(request) else ['hosting']):
        messages.error(request, 'Destino no disponible.')
    elif request.POST.get('destino') != 'windows' and not diagnostico()['valido']:
        messages.error(request, 'Revisa el diagnóstico del almacenamiento y de la clave antes de crear la copia.')
    elif request.POST.get('tipo') not in dict(TrabajoBackup.TIPO):
        messages.error(request, 'Selecciona un tipo de copia válido.')
    else:
        if request.POST.get('destino') != 'windows' and request.POST['tipo'] in {'db', 'full'}:
            try:
                _clave()
            except BackupError:
                messages.error(request, 'Configura una clave de cifrado válida antes de respaldar la base de datos.')
                return redirect('tickets:backups')
        job = TrabajoBackup.objects.create(zip_protegido=request.POST.get('zip_protegido') == '1', destino='windows' if request.POST.get('destino') == 'windows' else 'hosting', tipo=request.POST['tipo'], nombre=request.POST.get('nombre', '')[:100], descripcion=request.POST.get('descripcion', '')[:500], responsable=request.user, responsable_nombre=request.user.nombre or request.user.email)
        _registrar(request, 'solicitado', detalle=f'Trabajo {job.pk}')
        messages.success(request, 'Copia en cola. Se procesará cuando se ejecute el trabajador de backups.')
    return redirect('tickets:backups')


@admin_required
@require_POST
def configurar_backup(request):
    from datetime import time
    from .services.backups import BackupError, _clave
    if not _autenticar(request):
        messages.error(request, 'No se pudo confirmar tu contraseña o hay demasiados intentos.')
        return redirect('tickets:backups')
    destino = request.POST.get('destino', 'hosting')
    if destino not in ('windows', 'hosting') or (destino == 'windows' and not disponible(request) and request.POST.get('habilitado') == '1'):
        messages.error(request, 'Destino no disponible.')
        return redirect('tickets:backups')
    if destino == 'hosting' and request.POST.get('habilitado') == '1' and not _directorio():
        messages.error(request, 'Configura el almacenamiento privado antes de activar la programación.')
        return redirect('tickets:backups')
    tipo, frecuencia = request.POST.get('tipo'), request.POST.get('frecuencia')
    if destino == 'hosting' and request.POST.get('habilitado') == '1' and tipo in {'db', 'full'}:
        try:
            _clave()
        except BackupError:
            messages.error(request, 'Configura una clave de cifrado válida antes de activar esta programación.')
            return redirect('tickets:backups')
    try:
        hora = time.fromisoformat(request.POST.get('hora', ''))
        dia_semana = int(request.POST.get('dia_semana', 6))
        dia_mes = int(request.POST.get('dia_mes', 1))
        retencion = int(request.POST.get('retencion', 7))
        if tipo not in dict(TrabajoBackup.TIPO) or frecuencia not in {'diaria', 'semanal', 'mensual'} or not (0 <= dia_semana <= 6 and 1 <= dia_mes <= 31 and 1 <= retencion <= 365):
            raise ValueError
    except (TypeError, ValueError):
        messages.error(request, 'Revisa los datos de programación y retención.')
        return redirect('tickets:backups')
    programa, _ = ProgramaBackup.objects.update_or_create(tipo=tipo, defaults={'destino': destino, 'frecuencia': frecuencia, 'hora': hora, 'dia_semana': dia_semana, 'dia_mes': dia_mes, 'retencion': retencion, 'habilitado': request.POST.get('habilitado') == '1', 'notificar_exito': request.POST.get('notificar_exito') == '1', 'notificar_error': request.POST.get('notificar_error') == '1'})
    _registrar(request, 'configuracion', detalle=f'Programa {programa.pk}')
    messages.success(request, 'Configuración guardada. La ejecución requiere almacenamiento privado y Cron.')
    return redirect('tickets:backups')


@admin_required
@require_POST
def accion_backup(request, pk):
    from django.shortcuts import get_object_or_404
    if not _autenticar(request):
        messages.error(request, 'No se pudo confirmar tu contraseña o hay demasiados intentos.')
        return redirect('tickets:backups')
    job = get_object_or_404(TrabajoBackup, pk=pk, destino='hosting', estado='completado')
    carpeta = _directorio()
    if not carpeta or not _NOMBRE.fullmatch(job.archivo):
        raise Http404
    ruta = carpeta / job.archivo
    if ruta.is_symlink() or not ruta.is_file():
        messages.error(request, 'No se encontró la copia.')
        return redirect('tickets:backups')
    accion = request.POST.get('accion')
    if accion == 'proteger':
        if TrabajoBackup.objects.filter(pk=job.pk, estado='completado').update(protegido=not job.protegido):
            _registrar(request, 'proteccion', job.archivo, 'Protegido' if not job.protegido else 'Sin protección')
            messages.success(request, 'Protección de la copia actualizada.')
    elif accion == 'verificar':
        verificacion = TrabajoBackup.objects.create(tipo=job.tipo, operacion='verificar', objetivo=job, nombre=f'Verificación: {job.nombre or job.archivo}'[:100], responsable=request.user, responsable_nombre=request.user.nombre or request.user.email)
        _registrar(request, 'verificacion_solicitada', job.archivo, f'Trabajo {verificacion.pk}')
        messages.success(request, 'Verificación en cola. Se procesará con el trabajador de backups.')
    elif accion == 'eliminar':
        bloqueo = carpeta / '.dogger_backup_lock'
        try:
            bloqueo.mkdir(mode=0o700)
        except FileExistsError:
            messages.error(request, 'Hay una operación de backup en curso o un bloqueo pendiente de revisión.')
            return redirect('tickets:backups')
        try:
            if not TrabajoBackup.objects.filter(pk=job.pk, estado='completado', protegido=False).update(estado='eliminando'):
                messages.error(request, 'La copia está protegida o ya no está disponible.')
            else:
                try:
                    ruta.unlink()
                except OSError:
                    TrabajoBackup.objects.filter(pk=job.pk, estado='eliminando').update(estado='completado')
                    messages.error(request, 'No se pudo eliminar la copia.')
                else:
                    TrabajoBackup.objects.filter(pk=job.pk, estado='eliminando').update(estado='eliminado')
                    _registrar(request, 'eliminacion', job.archivo)
                    messages.success(request, 'Copia eliminada.')
        finally:
            bloqueo.rmdir()
    else:
        raise Http404
    return redirect('tickets:backups')


@admin_required
@never_cache
@require_POST
def descargar_backup(request, nombre):
    if not _autenticar(request):
        messages.error(request, 'No se pudo confirmar tu contraseña o hay demasiados intentos.')
        return redirect('tickets:backups')
    carpeta = _directorio()
    if not carpeta or not _NOMBRE.fullmatch(nombre):
        raise Http404
    archivo = carpeta / nombre
    if archivo.is_symlink() or not archivo.is_file():
        raise Http404
    try:
        import tempfile
        import zipfile
        from .services.backups import BackupError, exportar_backup_descifrado
        if zipfile.is_zipfile(archivo):
            with zipfile.ZipFile(archivo) as zip_original:
                descifrar = 'manifest.json' in zip_original.namelist() and any(n.startswith('database/') and n.endswith('.aesgcm') for n in zip_original.namelist())
        else:
            descifrar = False
        if descifrar:
            manejador = tempfile.TemporaryFile(mode='w+b', dir=carpeta)
            try:
                exportar_backup_descifrado(archivo, manejador)
            except Exception:
                manejador.close()
                raise
            nombre_descarga = nombre[:-4] + '_sin_cifrar.zip'
        else:
            manejador = archivo.open('rb')
            nombre_descarga = nombre
        _registrar(request, 'descarga', archivo=nombre, detalle='Exportación sin cifrar' if descifrar else '')
        return FileResponse(manejador, as_attachment=True, filename=nombre_descarga)
    except (BackupError, zipfile.BadZipFile, ValueError):
        messages.error(request, 'No se pudo verificar o descifrar la copia. Comprueba que la clave original esté disponible.')
        return redirect('tickets:backups')
    except OSError:
        raise Http404
