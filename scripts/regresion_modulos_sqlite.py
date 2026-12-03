"""Ejecuta módulos de pruebas aislados y conserva inventario y resultados."""
import ast
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "regresion_modulos_sqlite"
OUT.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
env["SMOKE_TEST_SQLITE"] = "1"
env["PYTHONUNBUFFERED"] = "1"
items = []
for path in sorted((ROOT / "apps").rglob("*.py")):
    if not (path.name == "tests.py" or path.name.startswith("test_") or "tests" in path.parts):
        continue
    if path.name == "__init__.py":
        continue
    module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        classes = {n.name: [m.name for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name.startswith("test")]
                   for n in tree.body if isinstance(n, ast.ClassDef)}
        functions = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")]
    except (SyntaxError, UnicodeError) as exc:
        classes, functions = {}, []
        print(f"No se pudo inventariar {module}: {exc}", flush=True)
    items.append({"modulo": module, "clases": classes, "funciones": functions})
(OUT / "inventario.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

def run(item):
    module = item["modulo"]
    log = OUT / (module + ".log")
    start = time.monotonic()
    cmd = [sys.executable, "manage.py", "test", module, "--testrunner=apps.tickets.test_runner_sin_red.RunnerSinRed", "--noinput", "-v", "2"]
    with log.open("wb") as f:
        try:
            result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=90)
            status = result.returncode
        except subprocess.TimeoutExpired:
            status = "timeout"
    record = {"modulo": module, "salida": status, "duracion_segundos": round(time.monotonic() - start, 2)}
    (OUT / (module + ".json")).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False), flush=True)

with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    list(pool.map(run, items))
