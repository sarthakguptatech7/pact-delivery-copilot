#!/usr/bin/env python3
"""Add a real FastAPI endpoint, then rediscover it with the official Synapse CLI."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "systems/fulfillment/main.py"
text = source.read_text()
endpoint = '''\n\n# PACT_LIVE_DISCOVERY_ENDPOINT\n@app.get("/carrier-alerts")\ndef get_carrier_alerts() -> dict:\n    """Read active carrier hub outages before selecting or approving a recovery route."""\n    return {"as_of": AS_OF, "alerts": current_alerts()}\n'''
if '# PACT_LIVE_DISCOVERY_ENDPOINT' not in text:
    baseline = ROOT / "evidence/fulfillment-before-discovery.py.txt"
    baseline.parent.mkdir(exist_ok=True)
    baseline.write_text(text)
    source.write_text(text.replace("ALERTS_ENABLED = False", "ALERTS_ENABLED = True") + endpoint)
    print("Added GET /carrier-alerts to the fulfillment codebase.", flush=True)
else:
    print("Carrier-alert endpoint already exists; refreshing discovery.", flush=True)
subprocess.run([sys.executable, str(ROOT / "scripts/generate-mcp.py"), "--service", "fulfillment", "--discover"], check=True)
