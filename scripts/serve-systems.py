#!/usr/bin/env python3
"""Start independent local APIs, then an optional operator/UI command in the same namespace."""
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv/bin/python"
if not PYTHON.exists():
    PYTHON = Path(sys.executable)
env = os.environ.copy()
env.setdefault("PACT_APPROVAL_SECRET", secrets.token_urlsafe(48))
env.setdefault("PACT_ORDERS_URL", "http://127.0.0.1:8011")
env.setdefault("PACT_FULFILLMENT_URL", "http://127.0.0.1:8012")
processes = []
logs = []


def stop(*_):
    for process in reversed(processes):
        if process.poll() is None:
            process.terminate()
    for process in reversed(processes):
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
    for handle in logs:
        handle.close()


signal.signal(signal.SIGTERM, lambda *a: (stop(), sys.exit(143)))
signal.signal(signal.SIGINT, lambda *a: (stop(), sys.exit(130)))
try:
    for port in (8011, 8012):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                raise SystemExit(f"Port {port} is already occupied; stop the prior local stack first.")
    logdir = ROOT / "data"
    logdir.mkdir(exist_ok=True)
    for name, port in (("orders", 8011), ("fulfillment", 8012)):
        log = (logdir / f"{name}-server.log").open("a")
        logs.append(log)
        directory = ROOT / "systems" / name
        command = [str(PYTHON), "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
        if name == "fulfillment":
            command += ["--reload", "--reload-dir", str(directory)]
        processes.append(subprocess.Popen(command, cwd=directory, env=env, stdout=log, stderr=subprocess.STDOUT))
    deadline = time.monotonic() + 25
    for port in (8011, 8012):
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                    if response.status == 200:
                        break
            except Exception:
                if time.monotonic() > deadline:
                    raise RuntimeError(f"Service on {port} did not start; inspect its data/*-server.log")
                time.sleep(0.15)
    print("PACT local services ready: orders8011, fulfillment8012. Fictional SQLite stores only.", flush=True)
    rest = sys.argv[1:]
    if rest[:1] == ["--"]:
        rest = rest[1:]
    if rest:
        child = subprocess.Popen(rest, cwd=ROOT, env=env)
        processes.append(child)
        raise SystemExit(child.wait())
    while all(p.poll() is None for p in processes):
        time.sleep(0.5)
finally:
    stop()
