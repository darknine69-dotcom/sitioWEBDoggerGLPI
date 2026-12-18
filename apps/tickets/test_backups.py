from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse


class BackupsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user("backup-admin@example.com", "Admin", "pass", rol="admin")
        cls.tecnico = get_user_model().objects.create_user("backup-tecnico@example.com", "Técnico", "pass", rol="tecnico")

    def test_admin_lista_y_descarga_solo_zip_configurados(self):
        with TemporaryDirectory() as carpeta, patch.dict("os.environ", {"DOGGER_BACKUP_DIR": carpeta}):
            Path(carpeta, "copia.zip").write_bytes(b"backup-de-prueba")
            Path(carpeta, "secreto.txt").write_text("privado")
            self.client.force_login(self.admin)
            respuesta = self.client.get(reverse("tickets:backups"))
            self.assertContains(respuesta, "copia.zip")
            self.assertNotContains(respuesta, "secreto.txt")
            archivo = self.client.post(reverse("tickets:descargar_backup", args=["copia.zip"]), {"password": "pass"})
            self.assertEqual(archivo.status_code, 200)
            self.assertEqual(b"".join(archivo.streaming_content), b"backup-de-prueba")
            self.assertEqual(self.client.post(reverse("tickets:descargar_backup", args=["secreto.txt"]), {"password": "pass"}).status_code, 404)

    def test_confirmacion_cuenta_y_bloqueo(self):
        from django.contrib.messages import get_messages
        from apps.accounts.seguridad import limpiar
        from .models import TrabajoBackup
        identidad = f'backup:{self.admin.pk}'
        limpiar('backup', identidad)
        self.addCleanup(limpiar, 'backup', identidad)
        self.client.force_login(self.admin)
        crear = reverse('tickets:crear_backup')
        descargar = reverse('tickets:descargar_backup', args=['copia.zip'])
        def aviso(url, **datos):
            response = self.client.post(url, datos)
            return str(list(get_messages(response.wsgi_request))[-1])
        self.assertIn('No se recibió', aviso(crear))
        self.assertIn('Escribe', aviso(descargar, password='   '))
        with patch('apps.tickets.views_backups.disponible', return_value=True):
            self.client.post(crear, dict(password=' pass ', tipo='media', destino='windows', zip_protegido='1'))
            self.assertEqual(TrabajoBackup.objects.count(), 1)
        with TemporaryDirectory() as carpeta, patch.dict('os.environ', DOGGER_BACKUP_DIR=carpeta):
            Path(carpeta, 'copia.zip').write_bytes(b'prueba')
            r = self.client.post(descargar, {'password':'pass '})
            self.assertEqual(b''.join(r.streaming_content), b'prueba')
            for _ in range(4):
                self.assertIn('incorrecta', aviso(crear, password='mal'))
            self.assertIn('15 minutos', aviso(descargar, password='mal'))
            self.assertIn('15 minutos', aviso(descargar, password='pass'))

    def test_destinos_y_confirmacion(self):
        from apps.tickets.models import TrabajoBackup
        self.client.force_login(self.admin)
        url = reverse('tickets:crear_backup')
        data = dict(tipo='media', password='pass', destino='windows')
        with patch('apps.tickets.views_backups.disponible', return_value=True):
            self.client.post(url, data)
            self.assertFalse(TrabajoBackup.objects.exists())
            self.client.post(url, dict(data, zip_protegido='1'))
            self.assertTrue(TrabajoBackup.objects.get().zip_protegido)
            self.client.post(url, dict(data, acepto_sin_cifrar='1'))
            self.assertEqual(TrabajoBackup.objects.filter(zip_protegido=False).count(), 1)
    def test_tecnico_no_puede_acceder(self):
        self.client.force_login(self.tecnico)
        self.assertEqual(self.client.get(reverse("tickets:backups")).status_code, 403)
        self.assertEqual(self.client.get(reverse("tickets:descargar_backup", args=["copia.zip"])).status_code, 403)
        self.assertEqual(self.client.post(reverse("tickets:crear_backup"), {"tipo": "media", "password": "pass"}).status_code, 403)

    def test_descarga_y_creacion_exigen_reautenticacion(self):
        from apps.tickets.models import TrabajoBackup
        with TemporaryDirectory() as carpeta, patch.dict("os.environ", {"DOGGER_BACKUP_DIR": carpeta}):
            Path(carpeta, "copia.zip").write_bytes(b"backup-de-prueba")
            self.client.force_login(self.admin)
            respuesta = self.client.post(reverse("tickets:descargar_backup", args=["copia.zip"]), {"password": "incorrecta"})
            self.assertEqual(respuesta.status_code, 302)
            self.client.post(reverse("tickets:crear_backup"), {"tipo": "media", "password": "incorrecta"})
            self.assertFalse(TrabajoBackup.objects.exists())

    def test_proteccion_csrf_en_creacion(self):
        from django.test import Client
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.admin)
        self.assertEqual(cliente.post(reverse('tickets:crear_backup'), {'tipo': 'media', 'password': 'pass'}).status_code, 403)

    def test_sin_directorio_no_finge_copias(self):
        with patch.dict("os.environ", {"DOGGER_BACKUP_DIR": ""}):
            self.client.force_login(self.admin)
            self.assertContains(self.client.get(reverse("tickets:backups")), "Almacenamiento no disponible")

    def test_rechaza_directorio_dentro_de_media(self):
        with TemporaryDirectory() as carpeta, override_settings(MEDIA_ROOT=carpeta), patch.dict("os.environ", {"DOGGER_BACKUP_DIR": carpeta}):
            self.client.force_login(self.admin)
            self.assertContains(self.client.get(reverse("tickets:backups")), "Almacenamiento no disponible")


class MotorBackupsTest(TransactionTestCase):
    def test_descarga_descifrada_conserva_original_y_valida_archivo(self):
        import base64
        import io
        import zipfile
        from apps.tickets.services.backups import generar_backup, verificar_backup
        admin = get_user_model().objects.create_user('descarga@example.invalid', 'Admin', 'clave', rol='admin')
        with TemporaryDirectory() as temporal:
            raiz = Path(temporal)
            proyecto, media, copias, estaticos = (raiz / n for n in ('proyecto', 'media', 'copias', 'estaticos'))
            for carpeta in (proyecto, media, copias, estaticos):
                carpeta.mkdir()
            clave = base64.urlsafe_b64encode(b'K' * 32).decode()
            with override_settings(BASE_DIR=proyecto, MEDIA_ROOT=media, STATIC_ROOT=estaticos), patch.dict('os.environ', {'DOGGER_BACKUP_DIR': str(copias), 'DOGGER_BACKUP_KEY': clave}):
                nombre, _, _ = generar_backup('db')
                self.client.force_login(admin)
                respuesta = self.client.post(reverse('tickets:descargar_backup', args=[nombre]), {'password': 'clave'})
                self.assertEqual(respuesta.status_code, 200)
                contenido = b''.join(respuesta.streaming_content)
                respuesta.close()
                with zipfile.ZipFile(io.BytesIO(contenido)) as descarga:
                    self.assertIn('database/database.sqlite3', descarga.namelist())
                    self.assertTrue(descarga.read('database/database.sqlite3').startswith(b'SQLite format 3'))
                self.assertEqual(verificar_backup(copias / nombre)['cifrado_base'], 'AES-256-GCM')

    def test_cuatro_tipos_integridad_y_restauracion_sqlite_aislada(self):
        import base64
        import sqlite3
        from contextlib import closing
        from django.core.management import call_command
        from apps.tickets.models import ReservaConsecutivo, SecuenciaConsecutivo, Ticket
        from apps.tickets.test_helpers import crear_ticket_prueba
        from apps.tickets.services.backups import generar_backup, verificar_backup

        user = get_user_model().objects.create_user('restauracion@example.com', 'Restauración', 'clave', rol='usuario')
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={'ultimo': 0})
        ticket = crear_ticket_prueba(titulo='Copia verificable', descripcion='Prueba', solicitante_nombre=user.nombre, solicitante_email=user.email)
        with TemporaryDirectory() as temporal:
            raiz = Path(temporal)
            proyecto, media, copias, estaticos = (raiz / nombre for nombre in ('proyecto', 'media', 'copias', 'estaticos'))
            for carpeta in (proyecto, media, copias, estaticos):
                carpeta.mkdir()
            (proyecto / 'apps').mkdir()
            (proyecto / 'apps' / 'app.py').write_text('print(1)', encoding='utf-8')
            (proyecto / '.env').write_text('SECRET_KEY=no-respaldar', encoding='utf-8')
            (media / 'evidencia.txt').write_text('evidencia', encoding='utf-8')
            key = base64.urlsafe_b64encode(b'A' * 32).decode()
            with override_settings(BASE_DIR=proyecto, MEDIA_ROOT=media, STATIC_ROOT=estaticos), patch.dict('os.environ', {'DOGGER_BACKUP_DIR': str(copias), 'DOGGER_BACKUP_KEY': key}):
                nombres = {}
                for tipo in ('db', 'media', 'source', 'full'):
                    nombre, _, _ = generar_backup(tipo, 'Prueba')
                    nombres[tipo] = nombre
                    manifest = verificar_backup(copias / nombre)
                    self.assertEqual(manifest['tipo'], tipo)
                    self.assertNotIn('project/.env', [entrada['ruta'] for entrada in manifest['archivos']])
                    if tipo in ('source', 'full'):
                        self.assertIn('project/apps/app.py', [entrada['ruta'] for entrada in manifest['archivos']])
                destino = raiz / 'restauracion-aislada'
                call_command('probar_restauracion_backup', nombres['full'], destino=str(destino), confirmar='RESTAURAR-AISLADO')
                self.assertEqual((destino / 'media' / 'evidencia.txt').read_text(encoding='utf-8'), 'evidencia')
                with closing(sqlite3.connect(str(destino / 'database' / 'database.sqlite3'))) as db:
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                    tabla_ticket = Ticket._meta.db_table.replace('"', '""')
                    tabla_usuario = get_user_model()._meta.db_table.replace('"', '""')
                    tabla_secuencia = SecuenciaConsecutivo._meta.db_table.replace('"', '""')
                    tabla_reserva = ReservaConsecutivo._meta.db_table.replace('"', '""')
                    self.assertEqual(db.execute(f'SELECT COUNT(*) FROM "{tabla_ticket}" WHERE codigo = ?', [ticket.codigo]).fetchone()[0], 1)
                    self.assertEqual(db.execute(f'SELECT COUNT(*) FROM "{tabla_usuario}" WHERE email = ?', [user.email]).fetchone()[0], 1)
                    self.assertGreaterEqual(db.execute(f'SELECT ultimo FROM "{tabla_secuencia}" WHERE id = 1').fetchone()[0], ticket.consecutivo_global)
                    self.assertEqual(db.execute(f'SELECT COUNT(*) FROM "{tabla_reserva}" WHERE consecutivo = ?', [ticket.consecutivo_global]).fetchone()[0], 1)

    def test_cola_programacion_y_bloqueo(self):
        from datetime import time
        from django.core.management import call_command
        from django.utils import timezone
        from apps.tickets.models import ProgramaBackup, TrabajoBackup
        with TemporaryDirectory() as temporal:
            raiz = Path(temporal)
            proyecto, media, copias, estaticos = (raiz / nombre for nombre in ('proyecto', 'media', 'copias', 'estaticos'))
            for carpeta in (proyecto, media, copias, estaticos): carpeta.mkdir()
            (media / 'imagen.txt').write_text('prueba', encoding='utf-8')
            with override_settings(BASE_DIR=proyecto, MEDIA_ROOT=media, STATIC_ROOT=estaticos), patch.dict('os.environ', {'DOGGER_BACKUP_DIR': str(copias)}):
                ProgramaBackup.objects.update_or_create(tipo='media', defaults={'habilitado': True, 'frecuencia': 'diaria', 'hora': time(0), 'retencion': 1})
                call_command('ejecutar_backups_programados')
                call_command('ejecutar_backups_programados')
                self.assertEqual(TrabajoBackup.objects.filter(tipo='media').count(), 1)
                bloqueo = copias / '.dogger_backup_lock'
                bloqueo.mkdir()
                call_command('procesar_backups')
                self.assertEqual(TrabajoBackup.objects.get(tipo='media').estado, 'pendiente')
                bloqueo.rmdir()
                call_command('procesar_backups')
                self.assertEqual(TrabajoBackup.objects.get(tipo='media').estado, 'completado')

    def test_clave_incorrecta_y_copia_manipulada(self):
        import base64
        import zipfile
        from apps.tickets.services.backups import BackupError, generar_backup, verificar_backup
        with TemporaryDirectory() as temporal:
            raiz = Path(temporal)
            proyecto, media, copias, estaticos = (raiz / nombre for nombre in ('proyecto', 'media', 'copias', 'estaticos'))
            for carpeta in (proyecto, media, copias, estaticos): carpeta.mkdir()
            key = base64.urlsafe_b64encode(b'A' * 32).decode()
            with override_settings(BASE_DIR=proyecto, MEDIA_ROOT=media, STATIC_ROOT=estaticos), patch.dict('os.environ', {'DOGGER_BACKUP_DIR': str(copias), 'DOGGER_BACKUP_KEY': key}):
                nombre, _, _ = generar_backup('db')
                with patch.dict('os.environ', {'DOGGER_BACKUP_KEY': base64.urlsafe_b64encode(b'B' * 32).decode()}):
                    with self.assertRaises(BackupError): verificar_backup(copias / nombre)
                with zipfile.ZipFile(copias / nombre, 'a') as z:
                    z.writestr('../intruso', 'contenido')
                with self.assertRaises(BackupError): verificar_backup(copias / nombre)

    def test_retencion_conserva_ultima_y_protegida_y_no_toca_ajenos(self):
        from django.core.management import call_command
        from apps.tickets.models import ProgramaBackup, TrabajoBackup
        with TemporaryDirectory() as temporal:
            raiz = Path(temporal)
            proyecto, media, copias, estaticos = (raiz / nombre for nombre in ('proyecto', 'media', 'copias', 'estaticos'))
            for carpeta in (proyecto, media, copias, estaticos): carpeta.mkdir()
            (media / 'foto.txt').write_text('prueba', encoding='utf-8')
            (copias / 'ajeno.zip').write_bytes(b'no gestionado')
            with override_settings(BASE_DIR=proyecto, MEDIA_ROOT=media, STATIC_ROOT=estaticos), patch.dict('os.environ', {'DOGGER_BACKUP_DIR': str(copias)}):
                ProgramaBackup.objects.update_or_create(tipo='media', defaults={'habilitado': True, 'frecuencia': 'diaria', 'hora': '02:00', 'retencion': 1})
                for _ in range(3): TrabajoBackup.objects.create(tipo='media')
                call_command('procesar_backups')
                trabajos = list(TrabajoBackup.objects.filter(tipo='media').order_by('pk'))
                TrabajoBackup.objects.filter(pk=trabajos[0].pk).update(protegido=True)
                call_command('limpiar_backups', aplicar=True)
                self.assertEqual(TrabajoBackup.objects.filter(tipo='media', estado='completado').count(), 2)
                self.assertTrue((copias / trabajos[0].archivo).exists())
                self.assertTrue((copias / trabajos[-1].archivo).exists())
                self.assertTrue((copias / 'ajeno.zip').exists())

    def test_errores_no_publican_copias_ni_dejan_temporales(self):
        from types import SimpleNamespace
        from apps.tickets.services.backups import BackupError, generar_backup
        with TemporaryDirectory() as temporal:
            raiz = Path(temporal)
            proyecto, media, copias, estaticos = (raiz / nombre for nombre in ('proyecto', 'media', 'copias', 'estaticos'))
            for carpeta in (proyecto, media, copias, estaticos): carpeta.mkdir()
            (media / 'imagen.txt').write_text('prueba', encoding='utf-8')
            with override_settings(BASE_DIR=proyecto, MEDIA_ROOT=media, STATIC_ROOT=estaticos), patch.dict('os.environ', {'DOGGER_BACKUP_DIR': str(copias)}):
                with patch('apps.tickets.services.backups.shutil.disk_usage', return_value=SimpleNamespace(free=1)):
                    with self.assertRaises(BackupError): generar_backup('media')
                with patch('zipfile.ZipFile.open', side_effect=OSError('Fallo simulado')):
                    with self.assertRaises(OSError): generar_backup('media')
                self.assertEqual(list(copias.iterdir()), [])
