"""Reset fictional fixtures, then expose the generated read tools to an external agent.

Run as the child of serve-systems.py so the APIs share this process namespace.
This is an interactive transport, not an internal model implementation.
"""
import json
import os
import sys
import urllib.request

for port in (8011, 8012):
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/demo/reset",
        data=json.dumps({"confirmation": "RESET_FICTIONAL_FIXTURES"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 200:
            raise SystemExit("Could not reset the fictional fixture")
os.execv(sys.executable, [sys.executable, "-m", "agent.session", *sys.argv[1:]])
