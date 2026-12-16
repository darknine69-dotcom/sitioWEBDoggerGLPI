"""Ejecuta módulos de pruebas aislados y conserva inventario y resultados."""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "regresion_modulos_sqlite"
OUT.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
env["SMOKE_TEST_SQLITE"] = "1"
env["PYTHONUNBUFFERED"] = "1"
parser = argparse.ArgumentParser()
parser.add_argument("--timeout", type=int, default=300)
parser.add_argument("--workers", type=int, default=2)
parser.add_argument("--modulo", action="append", default=[])
args = parser.parse_args()
if args.timeout < 1 or args.workers < 1:
    parser.error("timeout y workers deben ser positivos")
items = json.loads((OUT / "inventario.json").read_text(encoding="utf-8"))
if args.modulo:
    known = {item["modulo"] for item in items}
    unknown = set(args.modulo) - known
    if unknown:
        parser.error(f"Módulos no inventariados: {', '.join(sorted(unknown))}")
    items = [item for item in items if item["modulo"] in args.modulo]
else:
    def pendiente(item):
        path = OUT / (item["modulo"] + ".json")
        try:
            return json.loads(path.read_text(encoding="utf-8"))["salida"] != 0
        except (OSError, ValueError, KeyError):
            return True
    items = [item for item in items if pendiente(item)]

def run(item):
    module = item["modulo"]
    log = OUT / (module + ".log")
    previous = OUT / (module + ".json")
    if log.exists() or previous.exists():
        archive = OUT / "historial"
        archive.mkdir(exist_ok=True)
        suffix = str(time.time_ns())
        for path in (log, previous):
            if path.exists():
                shutil.copy2(path, archive / (path.stem + "." + suffix + path.suffix))
    start = time.monotonic()
    previous.write_text(json.dumps({"modulo": module, "salida": "en_ejecucion"}), encoding="utf-8")
    launch = "import faulthandler,runpy; faulthandler.dump_traceback_later(90, repeat=True); runpy.run_path('manage.py', run_name='__main__')"
    cmd = [sys.executable, "-u", "-c", launch, "test", module, "--testrunner=apps.tickets.test_runner_sin_red.RunnerSinRed", "--noinput", "-v", "2"]
    with log.open("wb") as f:
        try:
            result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=args.timeout)
            status = result.returncode
        except subprocess.TimeoutExpired:
            status = "timeout"
    record = {"modulo": module, "salida": status, "duracion_segundos": round(time.monotonic() - start, 2)}
    tmp = previous.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    tmp.replace(previous)
    print(json.dumps(record, ensure_ascii=False), flush=True)
    return record

with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
    results = list(pool.map(run, items))
if any(result["salida"] != 0 for result in results):
    sys.exit(1)
