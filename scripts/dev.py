"""Start the two sample systems and the local Pact review application."""
from pathlib import Path
import argparse
import os
import sys

root = Path(__file__).resolve().parents[1]
os.chdir(root)
python = root / ".venv" / "bin" / "python"
if not python.exists():
    python = Path(sys.executable)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--host", default="0.0.0.0")
parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8789")))
parser.add_argument("--strictPort", action="store_true")
args = parser.parse_args()
port = args.port
if not 1 <= port <= 65535:
    raise SystemExit("PORT is outside the valid range")
os.execv(str(python), [
    str(python), str(root / "scripts" / "serve-systems.py"), "--",
    str(python), "-m", "agent.server", "--host", args.host, "--port", str(port),
])
