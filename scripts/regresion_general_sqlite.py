"""Ejecuta la regresión general en SQLite aislado con trazas y registro continuo."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

root = Path(__file__).resolve().parent.parent
out = root / "docs" / "regresion_modulos_sqlite"
out.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
env.update(SMOKE_TEST_SQLITE="1", PYTHONUNBUFFERED="1")
launch = "import faulthandler,runpy; faulthandler.dump_traceback_later(120, repeat=True); runpy.run_path('manage.py',run_name='__main__')"
cmd = [sys.executable, "-u", "-c", launch, "test", "--testrunner=apps.tickets.test_runner_sin_red.RunnerSinRed", "--noinput", "-v", "2"]
start = time.monotonic()
with (out / "suite_final.log").open("wb") as log:
    try:
        status = subprocess.run(cmd, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=5400).returncode
    except subprocess.TimeoutExpired:
        status = "timeout"
record = {"salida": status, "duracion_segundos": round(time.monotonic() - start, 2)}
(out / "suite_final.json").write_text(json.dumps(record), encoding="utf-8")
print(json.dumps(record), flush=True)
sys.exit(0 if status == 0 else 1)
