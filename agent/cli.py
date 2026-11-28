"""Read-only tool entry point for an external coding assistant.

This records real generated MCP calls; it does not impersonate an autonomous LLM.
Mutations are deliberately reserved for the reviewed workbench API.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .mcp_bridge import MCPBridge, PactError, scrub

ROOT = Path(__file__).resolve().parents[1]
READS = {"orders": {"list_orders", "get_order"},
         "fulfillment": {"list_shipments", "list_inventory", "list_routes", "carrier_alerts"}}


async def run(args):
    bridge = MCPBridge(ROOT)
    try:
        await bridge.start()
        if args.command == "tools":
            result = {"schemaHash": bridge.schema_hash, "tools": bridge.registry()}
        else:
            if args.operation not in READS.get(args.system, set()):
                raise PactError("READ_ONLY", "This coding-agent entry point exposes inspection only; review mutations in the workbench.")
            supplied = json.loads(args.arguments)
            if not isinstance(supplied, dict):
                raise PactError("ARGUMENTS", "Arguments must be a JSON object.")
            result = {"result": await bridge.call(args.system, args.operation, supplied,
                                                 intent=args.intent or "External coding assistant requested this read"),
                      "trace": bridge.trace, "schemaHash": bridge.schema_hash}
        print(json.dumps(scrub(result), indent=2))
        if args.out:
            target = (ROOT / args.out).resolve()
            if not target.is_relative_to(ROOT / "evidence") or target.suffix != ".json":
                raise PactError("OUTPUT_PATH", "Evidence output must be a JSON file inside evidence/.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(scrub(result), indent=2) + "\n")
    finally:
        await bridge.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["tools", "call"])
    parser.add_argument("system", nargs="?", choices=["orders", "fulfillment"])
    parser.add_argument("operation", nargs="?")
    parser.add_argument("--arguments", default="{}")
    parser.add_argument("--intent", default="")
    parser.add_argument("--out")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
