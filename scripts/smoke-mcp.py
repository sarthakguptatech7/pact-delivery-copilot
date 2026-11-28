#!/usr/bin/env python3
"""Exercise actual generated servers over MCP stdio against both running APIs."""
import asyncio
from contextlib import AsyncExitStack
from datetime import datetime, timezone
import json
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


def unpack(result):
    if result.isError:
        raise RuntimeError("MCP tool reported an error")
    if result.structuredContent:
        return result.structuredContent
    return json.loads(next(block.text for block in result.content if block.type == "text"))


async def main():
    manifest = json.loads((ROOT / "services/mcp_manifest.json").read_text())
    evidence = {"checked_at": datetime.now(timezone.utc).isoformat(), "transport": "real MCP stdio",
                "data": "fictional seeded SQLite applications", "model_inference": False, "services": {}}
    async with AsyncExitStack() as stack:
        for name, config in manifest["services"].items():
            command = str(ROOT / ".venv/bin/python") if (ROOT / ".venv/bin/python").exists() else config["command"]
            arguments = [str(ROOT / arg) if not Path(arg).is_absolute() else arg for arg in config["args"]]
            streams = await stack.enter_async_context(stdio_client(StdioServerParameters(command=command, args=arguments, env=config["env"])))
            session = await stack.enter_async_context(ClientSession(*streams))
            initialized = await session.initialize()
            listed = await session.list_tools()
            service = {"server": initialized.serverInfo.model_dump(), "tools": [tool.model_dump() for tool in listed.tools], "calls": []}
            for alias in (["list_orders", "get_order"] if name == "orders" else ["list_shipments", "list_inventory", "list_routes", "list_reservations"]):
                arguments = {"order_id": "O-1001"} if alias == "get_order" else {}
                result = unpack(await session.call_tool(config["tools"][alias], arguments))
                service["calls"].append({"tool": config["tools"][alias], "arguments": arguments, "result": result})
            if name == "orders":
                assert len(service["calls"][0]["result"]["orders"]) == 8
                attempted = await session.call_tool(config["tools"]["repair"], {"order_id": "O-1001", "expected_version": 1,
                    "reservation_id": "FORGED", "route_id": "R-01", "approval_id": "forged", "approval_token": "invalid.token", "idempotency_key": "forged-smoke"})
                assert attempted.isError, "Unsigned mutation must be rejected"
                service["unsigned_mutation_rejected"] = True
                unchanged = unpack(await session.call_tool(config["tools"]["get_order"], {"order_id": "O-1001"}))
                assert unchanged["order"]["version"] == 1
            evidence["services"][name] = service
    (ROOT / "evidence/mcp-smoke.json").write_text(json.dumps(evidence, indent=2) + "\n")
    (ROOT / "evidence/mcp-tools.json").write_text(json.dumps({name: service["tools"] for name, service in evidence["services"].items()}, indent=2) + "\n")
    print(json.dumps({"ok": True, "services": {name: {"tools": len(service["tools"]), "successful_calls": len(service["calls"])} for name, service in evidence["services"].items()}, "unsigned_mutation_rejected": True}))


if __name__ == "__main__":
    asyncio.run(main())
