#!/usr/bin/env python3
"""Run official pinned Synapse and preserve unmodified generated MCP artifacts."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {
    "orders": {"port": 8011, "paths": ["GET /orders", "GET /orders/{order_id}", "POST /orders/{order_id}/repair"],
               "tools": {"list_orders": "list_orders", "get_order": "get_order", "repair": "repair_order"}},
    "fulfillment": {"port": 8012, "paths": ["GET /shipments", "GET /inventory", "GET /routes", "GET /reservations", "POST /reservations", "POST /reservations/{reservation_id}/commit", "POST /reservations/{reservation_id}/release"],
                    "tools": {"list_shipments": "list_shipments", "list_inventory": "list_inventory", "list_routes": "list_routes", "list_reservations": "list_reservations", "reserve": "reserve_stock", "commit": "commit_reservation", "release": "release_reservation"}},
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--service", choices=list(SERVICES))
    parser.add_argument("--discover", action="store_true")
    parser.add_argument("--evidence-label", choices=["initial", "discover", "reset"])
    args = parser.parse_args()
    cli = ROOT / ".tools/node_modules/.bin/synapse"
    if not cli.exists():
        cli = ROOT / "node_modules/.bin/synapse"
    if not cli.exists():
        raise SystemExit("Install the pinned CLI first: npm install --prefix .tools --save-exact --legacy-peer-deps @2ndbrainlabs-ai/synapse-cli@0.1.9")
    version = subprocess.check_output([str(cli), "--version"], text=True).strip()
    if version != "0.1.9":
        raise SystemExit(f"Expected official CLI0.1.9, found {version!r}")
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    manifest_path = ROOT / "services/mcp_manifest.json"
    manifest_path.parent.mkdir(exist_ok=True)
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"synapse_version": version, "generation": "deterministic-local-auto", "services": {}}
    for name, config in SERVICES.items():
        if args.service and name != args.service:
            continue
        directory = ROOT / "systems" / name
        paths = list(config["paths"])
        aliases = dict(config["tools"])
        if name == "fulfillment" and '@app.get("/carrier-alerts")' in (directory / "main.py").read_text():
            paths.append("GET /carrier-alerts")
            aliases["carrier_alerts"] = "get_carrier_alerts"
        command = [str(cli), "build", "--local", "--provider", "ollama", "--auto", "--endpoints", ",".join(paths),
                   "--base-url", f"http://127.0.0.1:{config['port']}", "--server-name", f"pact-{name}"]
        if args.discover:
            command.append("--discover")
        result = subprocess.run(command, cwd=directory, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        label = args.evidence_label or ("discover" if args.discover else "initial")
        (evidence / f"synapse-{name}-{label}.log").write_text(result.stdout)
        print(result.stdout, end="", flush=True)
        if result.returncode:
            raise SystemExit(result.returncode)
        generated = sorted(directory.glob("synapse_auto_server*.py"), key=lambda p: p.stat().st_mtime_ns)
        if not generated:
            raise SystemExit("Synapse reported success but produced no server file")
        newest = generated[-1]
        stable = directory / "synapse_auto_server.py"
        content = newest.read_bytes()
        if newest != stable:
            stable.write_bytes(content)
        for redundant in generated:
            if redundant != stable:
                redundant.unlink()
        tree = ast.parse(content)
        tools = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for decorator in node.decorator_list:
                    if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute) and decorator.func.attr == "tool":
                        tools.append(next(k.value.value for k in decorator.keywords if k.arg == "name"))
        if not set(aliases.values()).issubset(tools):
            raise SystemExit(f"Generated tool mismatch: expected {aliases}, actual {tools}")
        manifest["services"][name] = {"command": "python3", "args": [str(stable.relative_to(ROOT))],
                                     "env": {"ENDPOINT_BASE_URL": f"http://127.0.0.1:{config['port']}"}, "tools": aliases}
        provenance = {"cli_package": "@2ndbrainlabs-ai/synapse-cli", "cli_version": version,
                      "official_source_commit": "26a4b1a99d3e6dd76dfbc72e17eabb9f0aaf002a",
                      "mode": "local-auto", "model_calls": 0, "synapse_account_required": False,
                      "note": "The supported keyless provider configuration is validated but never invoked in deterministic Auto mode.",
                      "selected_endpoints": paths, "generated_sha256": hashlib.sha256(content).hexdigest(),
                      "source_sha256": hashlib.sha256((directory / "main.py").read_bytes()).hexdigest(), "tools": tools}
        (evidence / f"synapse-{name}-{label}.json").write_text(json.dumps(provenance, indent=2) + "\n")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print("Wrote runtime transport manifest: services/mcp_manifest.json")


if __name__ == "__main__":
    main()
