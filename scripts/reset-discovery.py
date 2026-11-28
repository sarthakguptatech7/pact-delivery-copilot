#!/usr/bin/env python3
"""Restore the source before the demo's live endpoint addition, preserving discovery evidence."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "systems/fulfillment/main.py"
baseline = ROOT / "evidence/fulfillment-before-discovery.py.txt"
current = source.read_text()
marker = "\n\n# PACT_LIVE_DISCOVERY_ENDPOINT"
if marker in current:
    if not baseline.exists():
        raise SystemExit("Baseline is missing; refusing to replace the current source.")
    before = baseline.read_text()
    restored = current.split(marker, 1)[0].replace("ALERTS_ENABLED = True", "ALERTS_ENABLED = False")
    if restored != before:
        raise SystemExit("Source changed after discovery; refusing to overwrite those edits. Reconcile the baseline first.")
    source.write_text(before)
    print("Restored exact pre-discovery fulfillment source.", flush=True)
elif "ALERTS_ENABLED = False" not in current:
    raise SystemExit("Unexpected discovery state; inspect source before resetting.")
else:
    print("Fulfillment source is already at its pre-discovery baseline.", flush=True)
subprocess.run([sys.executable, str(ROOT / "scripts/generate-mcp.py"), "--service", "fulfillment", "--discover", "--evidence-label", "reset"], check=True)
