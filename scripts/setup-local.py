#!/usr/bin/env python3
"""Install the real CLI and Python dependencies, then regenerate portable MCP servers."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if sys.version_info < (3, 12):
    raise SystemExit("Use Python3.12 or newer: the official generated Python uses PEP701 f-strings.")
if not shutil.which("npm"):
    raise SystemExit("Node20+ and npm are required for the official Synapse CLI.")
version = subprocess.check_output(["node", "--version"], text=True).strip()
if int(version.removeprefix("v").split(".")[0]) < 20:
    raise SystemExit("Synapse0.1.9 requires Node20 or newer.")
python = ROOT / ".venv/bin/python"
if not python.exists():
    subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], check=True)
requirements = str(ROOT / "systems/orders/requirements.txt")
if shutil.which("uv"):
    subprocess.run(["uv", "pip", "install", "--python", str(python), "-r", requirements], check=True)
else:
    subprocess.run([str(python), "-m", "pip", "install", "-r", requirements], check=True)
subprocess.run(["npm", "install", "--prefix", str(ROOT / ".tools"), "--save-exact", "--no-audit", "--no-fund", "--legacy-peer-deps", "@2ndbrainlabs-ai/synapse-cli@0.1.9"], check=True)
subprocess.run([str(python), str(ROOT / "scripts/generate-mcp.py")], check=True)
print("Setup complete. No Synapse account, API key, model server, or Docker was required.")
