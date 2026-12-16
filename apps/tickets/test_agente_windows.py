import hashlib
import io
import json
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from wsgiref.simple_server import make_server, WSGIRequestHandler

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from agente_windows import agente
from . import backup_stream as stream
from .models import TrabajoBackup, ProgramaBackup, RegistroBackup


class External(TransactionTestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.media = self.root / 'uploads'
        self.source = self.root / 'project'
        self.source.mkdir()
        self.media.mkdir()
        (self.media / 'test.jpg').write_bytes(os.urandom(400000))
        (self.source / 'manage.py').write_bytes(b'print(1)')
        (self.source / '.env').write_bytes(b'omit')
        self.token = secrets.token_hex(32)
        self.key = secrets.token_bytes(32)
        self.url = reverse('tickets:backup_agente')
        self.enterContext(override_settings(BASE_DIR=self.source, MEDIA_ROOT=self.media,
                                            ALLOWED_HOSTS=['localhost', 'testserver']))
        self.enterContext(patch.dict(os.environ, DOGGER_AGENT_SHA256=hashlib.sha256(self.token.encode()).hexdigest()))

    def post(self, action='pull', **kwargs):
        return self.client.post(self.url, {'action': action, **kwargs}, secure=True,
                                content_type='application/json', HTTP_AUTHORIZATION='Bearer '+self.token)

    def test_auth_and_lease(self):
        self.assertEqual(self.client.post(self.url, secure=True).status_code, 403)
        self.assertEqual(self.client.post(self.url, HTTP_AUTHORIZATION='Bearer '+self.token).status_code, 403)
        job = TrabajoBackup.objects.create(tipo='media', destino='windows')
        first = self.post()
        self.assertEqual(self.post().status_code, 204)
        data = b''.join(first.streaming_content)
        self.assertEqual(data[-32:], hashlib.sha256(data[:-32]).digest())
        self.assertEqual(self.post('ack', job=job.pk, lease=first['X-Lease'], stream='bad').status_code, 409)
        job.refresh_from_db()
        self.assertEqual(job.estado, 'verificando')
        self.post('fail', job=job.pk, lease=first['X-Lease'])
        second = self.post()
        self.assertNotEqual(first['X-Lease'], second['X-Lease'])
        self.assertEqual(self.post('fail', job=job.pk, lease=first['X-Lease']).status_code, 409)
        list(second.streaming_content)

    def test_failures(self):
        raw = b''.join(stream.frames('media'))
        wire = raw + hashlib.sha256(raw).digest()
        path = self.root/'dogger_media_1.dg'
        for fault in [patch('agente_windows.agente.shutil.disk_usage', return_value=shutil._ntuple_diskusage(1,1,0)),
                      patch('agente_windows.agente.Cipher', side_effect=RuntimeError)]:
            with fault, self.assertRaises((OSError, RuntimeError)):
                agente.save(io.BytesIO(wire), path, self.key, 1, 'media')
            self.assertFalse(path.exists() or path.with_suffix('.part').exists())
        with self.assertRaises(Exception):
            agente.save(io.BytesIO(wire[:-14]), path, self.key, 1, 'media')
        agente.save(io.BytesIO(wire), path, self.key, 1, 'media')
        with self.assertRaises(Exception):
            agente.verify(path, os.urandom(32), 1, 'media')
        with path.open('r+b') as f:
            f.seek(-1, 2)
            last = f.read(1)
            f.seek(-1, 2)
            f.write(bytes([last[0] ^ 1]))
        with self.assertRaises(Exception):
            agente.verify(path, self.key, 1, 'media')

    def test_paths(self):
        for name in (b'media/../escape', b'media/C:evil', b'media/a\\b', b'media/CON'):
            raw = b'DOG1media ' + len(name).to_bytes(2,'big') + name + bytes(6)
            with self.assertRaises(ValueError):
                agente.parse(io.BytesIO(raw+hashlib.sha256(raw).digest()),'media',self.root)

    def test_concurrent_and_interrupted(self):
        job = TrabajoBackup.objects.create(tipo='media', destino='windows')
        first = self.post()
        iterator = iter(first.streaming_content)
        next(iterator)
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections
        from django.test import Client

        def competing_request():
            try:
                return Client().post(self.url, {'action': 'pull'}, secure=True,
                                     content_type='application/json', HTTP_AUTHORIZATION='Bearer '+self.token).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(lambda _: competing_request(), range(2))), [204, 204])
        first.close()
        job.refresh_from_db()
        self.assertEqual(job.estado, 'pendiente')
        for _ in range(2):
            response = self.post()
            self.post('fail', job=job.pk, lease=response['X-Lease'])
        job.refresh_from_db()
        self.assertEqual(job.estado, 'fallido')
        self.assertEqual(job.intento, 3)

    def test_schedule(self):
        ProgramaBackup.objects.update_or_create(tipo='media', defaults=dict(destino='windows', habilitado=True,
                                                frecuencia='diaria', hora='00:00'))
        with patch.dict(os.environ, DOGGER_BACKUP_DIR=str(self.root)):
            for _ in range(2):
                call_command('ciclo_backups')
        self.assertEqual(TrabajoBackup.objects.get().estado, 'pendiente')

    def tls(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'localhost')])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(123).not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(hours=1))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]), False)
                .add_extension(x509.BasicConstraints(ca=True,path_length=None), True).sign(key, hashes.SHA256()))
        crt, pem = self.root/'cert.pem', self.root/'key.pem'
        crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        pem.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(crt, pem)
        class Handler(WSGIRequestHandler):
            def get_environ(self):
                return dict(super().get_environ(), HTTPS='on')
        server = make_server('127.0.0.1', 0, get_wsgi_application(), handler_class=Handler)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return agente.Agent(dict(destino=str(self.root/'dest'), token=self.token,key=self.key.hex(),
                                 url=f'https://localhost:{server.server_port}'+self.url,ca=str(crt),retencion=1))

    def test_https_retry(self):
        client = self.tls()
        job = TrabajoBackup.objects.create(tipo='media', destino='windows')
        post = client.post
        def disconnect(action, **kwargs):
            if action == 'ack':
                raise ConnectionError
            return post(action, **kwargs)
        with patch.object(client,'post',disconnect), self.assertRaises(ConnectionError):
            client.run()
        job.refresh_from_db()
        self.assertEqual(job.estado, 'verificando')
        client.run()
        job.refresh_from_db()
        self.assertEqual(job.estado, 'completado')
        self.assertEqual(job.intento, 1)
        TrabajoBackup.objects.create(tipo='media', destino='windows')
        client.run()
        self.assertEqual(len(list(client.root.glob('*.dg'))),1)
        job.refresh_from_db()
        self.assertEqual(job.estado,'eliminado')

    def test_mysql_isolated(self):
        if not os.getenv('DOGGER_TEST_MYSQL_BIN'):
            self.skipTest('Requiere binarios MySQL de prueba')
        import pymysql
        bin_dir = Path(os.environ['DOGGER_TEST_MYSQL_BIN'])
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            port = s.getsockname()[1]
        data = self.root/'mysql'
        args = [str(bin_dir/'mysqld.exe'),'--no-defaults','--datadir='+str(data),'--basedir='+str(bin_dir.parent)]
        subprocess.run(args+['--initialize-insecure'],check=True,timeout=90)
        proc = subprocess.Popen(args+['--bind-address=127.0.0.1','--mysqlx=OFF','--port='+str(port),'--console','--no-monitor'],
                                stderr=subprocess.DEVNULL)
        def stop():
            if proc.poll() is None:
                proc.terminate()
                proc.wait(20)
        self.addCleanup(stop)
        for _ in range(100):
            self.assertIsNone(proc.poll())
            if (data / 'auto.cnf').is_file():
                try:
                    db = pymysql.connect(host='127.0.0.1',port=port,user='root',autocommit=True)
                    break
                except pymysql.OperationalError:
                    pass
            time.sleep(.2)
        else:
            self.fail('MySQL no inició')
        self.addCleanup(db.close)
        with db.cursor() as c:
            c.execute('SELECT @@datadir')
            self.assertEqual(Path(c.fetchone()[0]).resolve(), data.resolve())
            def shutdown():
                with db.cursor() as cursor:
                    cursor.execute('SHUTDOWN')
                proc.wait(25)
            self.addCleanup(shutdown)
            c.execute('CREATE DATABASE dogger_fixture')
            c.execute('CREATE DATABASE dogger_restored')
            c.execute('USE dogger_fixture')
            c.execute('CREATE TABLE ticket(id INT AUTO_INCREMENT PRIMARY KEY, code VARCHAR(30) UNIQUE) ENGINE=InnoDB')
            c.execute('CREATE TABLE comentario(id INT PRIMARY KEY, ticket INT, FOREIGN KEY(ticket) REFERENCES ticket(id)) ENGINE=InnoDB')
            c.execute("INSERT INTO ticket(code) VALUES ('DG-001'),('DG-002')")
            c.execute('INSERT INTO comentario VALUES(1,2)')
        cnf = self.root/'client.cnf'
        cnf.write_text('[client]\nuser=root\n')
        class TestDB:
            vendor = 'mysql'
            settings_dict = dict(HOST='127.0.0.1', PORT=port, NAME='dogger_fixture')
            cursor = db.cursor
        self.enterContext(patch.object(stream,'connection',TestDB()))
        self.enterContext(patch.dict(os.environ,DOGGER_AGENT_MY_CNF=str(cnf),PATH=str(bin_dir)))
        client = self.tls()
        for kind in ('db','source','media','full'):
            job = TrabajoBackup.objects.create(tipo=kind,destino='windows')
            with patch('apps.tickets.services.backups.tempfile.TemporaryDirectory', side_effect=AssertionError), \
                    patch('apps.tickets.services.backups.zipfile.ZipFile', side_effect=AssertionError):
                client.run()
            self.assertFalse(list(self.source.rglob('*.sql')) + list(self.source.rglob('*.zip')))
            job.refresh_from_db()
            self.assertEqual(job.estado,'completado',kind)
            out = self.root/kind
            out.mkdir()
            path = client.root/job.archivo
            self.assertEqual(agente.sha(path),job.checksum)
            agente.verify(path,self.key,job.pk,kind,out)
            self.assertTrue(RegistroBackup.objects.filter(accion='confirmado_windows',archivo=job.archivo).exists())
            self.assertFalse((out/'source/.env').exists())
            if kind in ('media','full'):
                self.assertEqual((out/'media/test.jpg').read_bytes(),(self.media/'test.jpg').read_bytes())
            if kind in ('source','full'):
                self.assertEqual((out/'source/manage.py').read_bytes(),(self.source/'manage.py').read_bytes())
        with (out/'database/database.sql').open('rb') as f:
            subprocess.run([str(bin_dir/'mysql.exe'),'--no-defaults','-h127.0.0.1','-P'+str(port),'-uroot',
                            'dogger_restored'],stdin=f,check=True,timeout=30)
        with db.cursor() as c:
            for table in ('ticket','comentario'):
                c.execute('SELECT * FROM dogger_fixture.'+table+' ORDER BY id')
                before = c.fetchall()
                c.execute('SELECT * FROM dogger_restored.'+table+' ORDER BY id')
                self.assertEqual(c.fetchall(),before)
            c.execute("INSERT INTO dogger_restored.ticket(code) VALUES('DG-003')")
            self.assertEqual(c.lastrowid,3)
            with self.assertRaises(pymysql.IntegrityError):
                c.execute('INSERT INTO dogger_restored.comentario VALUES(2,99)')
            c.execute('SELECT VERSION()')
            print('MySQL',c.fetchone()[0], 'HTTPS db/source/media/full, SQL, FK y AUTO_INCREMENT OK')

