"""Agente de extracción Dogger. Python 3.12+, cryptography."""
import argparse
import gzip
import hashlib
import http.client
import io
import json
import logging
import os
import re
import shutil
import ssl
import struct
import tempfile
import time
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

LIMIT = 2 * 1024**3
BLOCK = 128 * 1024
KINDS = ('db', 'full', 'source', 'media')


def check(ok):
    if not ok:
        raise ValueError('Formato o integridad incorrectos')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def parse(reader, kind, root=None):
    digest = hashlib.sha256()
    total = 0

    def take(n):
        nonlocal total
        total += n
        check(total <= LIMIT)
        data = reader.read(n)
        check(len(data) == n)
        digest.update(data)
        return data

    check(kind in KINDS and take(10) == b'DOG1' + kind.encode().ljust(6))
    names = set()
    while length := int.from_bytes(take(2), 'big'):
        check(length <= 1024 and len(names) < 50000)
        name = take(length).decode()
        parts = name.split('/')
        check(len(parts) > 1 and all(
            part and not part.startswith('.') and not part.endswith((' ', '.'))
            and not re.search(r'[\\:<>"|?*\x00-\x1f]', part)
            and not PureWindowsPath(part).is_reserved() for part in parts))
        check(name.casefold() not in names)
        names.add(name.casefold())
        check((name == 'database/database.sql' and kind in ('db', 'full')) or
              (parts[0] in ('media', 'source') and kind in (parts[0], 'full')))
        out = None
        if root:
            target = root.joinpath(*parts)
            check(target.resolve().is_relative_to(root.resolve()))
            target.parent.mkdir(parents=True, exist_ok=True)
            out = target.open('xb')
        try:
            while n := int.from_bytes(take(4), 'big'):
                check(n <= BLOCK)
                data = take(n)
                if out:
                    out.write(data)
        finally:
            if out:
                out.close()
    check(kind not in ('db', 'full') or 'database/database.sql' in names)
    check(reader.read(32) == digest.digest() and not reader.read(1))
    return digest.hexdigest()


def decrypt(path, key):
    with path.open('rb') as f:
        header = f.read(24)
        check(header[:4] == b'DGW1')
        remaining = f.seek(-16, 2) - len(header)
        check(0 < remaining <= LIMIT * 2)
        ctx = Cipher(algorithms.AES(key), modes.GCM(header[12:], f.read(16))).decryptor()
        ctx.authenticate_additional_data(header)
        f.seek(len(header))
        while remaining:
            data = f.read(min(BLOCK, remaining))
            check(data)
            remaining -= len(data)
            yield ctx.update(data)
        ctx.finalize()


class Reader(io.RawIOBase):
    def __init__(self, blocks):
        self.blocks = blocks
        self.pending = b''

    def readable(self):
        return True

    def readinto(self, buf):
        if not self.pending:
            self.pending = next(self.blocks, b'')
        n = min(len(buf), len(self.pending))
        buf[:n] = self.pending[:n]
        self.pending = self.pending[n:]
        return n


def verify(path, key, job, kind, restore=None):
    with path.open('rb') as f:
        check(f.read(12) == b'DGW1' + struct.pack('>Q', job))
    blocks = decrypt(path, key)
    try:
        with gzip.GzipFile(fileobj=io.BufferedReader(Reader(blocks))) as reader:
            result = parse(reader, kind, restore)
        check(next(blocks, None) is None)
        return result
    finally:
        blocks.close()


def save(response, path, key, job, kind):
    part = path.with_suffix('.part')
    part.unlink(missing_ok=True)
    start = time.monotonic()
    try:
        with part.open('xb') as f:
            header = b'DGW1' + struct.pack('>Q', job) + os.urandom(12)
            ctx = Cipher(algorithms.AES(key), modes.GCM(header[12:])).encryptor()
            ctx.authenticate_additional_data(header)
            f.write(header)

            class Sink:
                def write(self, data):
                    f.write(ctx.update(data))
                    return len(data)

            total = 0
            with gzip.GzipFile(filename='', fileobj=Sink(), mode='wb', compresslevel=5) as gz:
                while data := response.read(BLOCK):
                    if total // (8 << 20) != (total + len(data)) // (8 << 20) or not total:
                        if shutil.disk_usage(path.parent).free < 64 << 20:
                            raise OSError('Espacio insuficiente')
                    total += len(data)
                    check(total <= LIMIT + 32 and time.monotonic() - start < 2100)
                    gz.write(data)
            f.write(ctx.finalize() + ctx.tag)
            f.flush()
            os.fsync(f.fileno())
        stream = verify(part, key, job, kind)
        part.replace(path)
        check(verify(path, key, job, kind) == stream)
        return stream
    finally:
        part.unlink(missing_ok=True)


class Agent:
    def __init__(self, config):
        self.root = Path(config.get('destino', r'D:\Dogger\Backups'))
        self.key = bytes.fromhex(config['key'])
        self.token = config['token']
        self.url = urlsplit(config['url'])
        self.keep = int(config.get('retencion', 7))
        check(self.root.is_absolute() and len(self.key) == 32 and 1 <= self.keep <= 365)
        check(re.fullmatch('[a-f0-9]{64}', self.token) and self.key.hex() != self.token)
        check(self.url.scheme == 'https' and self.url.hostname and not self.url.username
              and not self.url.query and not self.url.fragment)
        self.tls = ssl.create_default_context(cafile=config.get('ca'))
        self.root.mkdir(parents=True, exist_ok=True)

    def post(self, action, **data):
        client = http.client.HTTPSConnection(self.url.hostname, self.url.port, context=self.tls, timeout=90)
        try:
            client.request('POST', self.url.path, json.dumps(dict(data, action=action)),
                           {'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json',
                            'Connection': 'close'})
            response = client.getresponse()
            if response.status not in (200, 204, 409):
                response.close()
                raise RuntimeError('HTTP %d' % response.status)
            return response
        except BaseException:
            client.close()
            raise

    def confirm(self, receipt):
        data = json.loads(receipt.read_text())
        path = receipt.with_suffix('.dg')
        kind = path.stem.split('_')[1]
        check(sha(path) == data['sha'] and verify(path, self.key, data['job'], kind) == data['stream'])
        with self.post('ack', **data) as result:
            if result.status == 409:
                receipt.unlink()
                return
            keep = json.loads(result.read(2048))['keep'] or self.keep
        check(type(keep) is int and 1 <= keep <= 365)
        records = sorted(self.root.glob('dogger_%s_*.ok' % kind), key=lambda p: p.stat().st_mtime_ns, reverse=True)
        valid = 1
        for old in records:
            item = json.loads(old.read_text())
            backup = old.with_suffix('.dg')
            check(backup.name == 'dogger_%s_%d.dg' % (kind, item['job']))
            if backup.exists():
                if backup.is_symlink() or sha(backup) != item['sha']:
                    logging.warning('Retención omitida por integridad: %s', backup.name)
                    continue
                if valid < keep:
                    valid += 1
                    continue
                backup.unlink()
            with self.post('pruned', **item) as result:
                check(result.status == 204)
                old.unlink()
        receipt.replace(receipt.with_suffix('.ok'))
        logging.info('Verificado y confirmado: %s', path.name)

    def run(self):
        for pending in self.root.glob('dogger_*.pending'):
            self.confirm(pending)
        with self.post('pull') as response:
            if response.status == 204:
                return
            check(response.status == 200)
            job = int(response.getheader('X-Job'))
            kind = response.getheader('X-Kind')
            lease = response.getheader('X-Lease')
            check(0 < job < 2**63 and kind in KINDS and re.fullmatch('[a-f0-9]{64}', lease))
            path = self.root / f'dogger_{kind}_{job}.dg'
            receipt = path.with_suffix('.pending')
            try:
                check(not path.with_suffix('.ok').exists())
                stream = save(response, path, self.key, job, kind)
                data = dict(job=job, lease=lease, stream=stream, sha=sha(path), size=path.stat().st_size)
                tmp = path.with_suffix('.tmp')
                with tmp.open('w') as f:
                    json.dump(data, f)
                    f.flush()
                    os.fsync(f.fileno())
                tmp.replace(receipt)
            except Exception:
                self.post('fail', job=job, lease=lease).close()
                raise
        self.confirm(receipt)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('config', type=Path)
    cli.add_argument('--restore', type=Path)
    cli.add_argument('--out', type=Path)
    args = cli.parse_args()
    agent = Agent(json.loads(args.config.read_text(encoding='utf-8-sig')))
    logging.basicConfig(filename=agent.root / 'agente.log', level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    if args.restore:
        check(args.out and not args.out.exists())
        match = re.fullmatch(r'dogger_(db|media|source|full)_(\d+)\.dg', args.restore.name)
        check(match)
        kind, job = match[1], int(match[2])
        verify(args.restore, agent.key, job, kind)
        with tempfile.TemporaryDirectory(dir=args.out.parent) as temp:
            stage = Path(temp) / 'restored'
            stage.mkdir()
            verify(args.restore, agent.key, job, kind, stage)
            stage.rename(args.out)
        print('Archivos verificados y extraídos; importe el SQL en una instancia aislada.')
        return
    import msvcrt
    with (agent.root / 'agente.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        for delay in (0, 5, 20):
            time.sleep(delay)
            try:
                agent.run()
                return
            except Exception as exc:
                logging.error('Intento fallido: %s', type(exc).__name__)
        raise SystemExit(1)


if __name__ == '__main__':
    main()

