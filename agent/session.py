"""Interactive read-only MCP session for a real external coding assistant.

Commands are JSON lines: {server, tool, arguments, intent?},
{final_answer: ...}, {reconnect: "fulfillment"}, or {finish: true}.
The external assistant supplies reasoning; this program is only transport.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from .cli import READS
from .mcp_bridge import MCPBridge, PactError, scrub

ROOT = Path(__file__).resolve().parents[1]


async def session(question: str, output: Path):
    bridge = MCPBridge(ROOT)
    record = {"metadata": {"project": "PACT", "question": question, "startedAt": time.time(),
                            "transport": "MCP stdio", "synthetic": True,
                            "reasoningSource": "External coding assistant supplied tool selections and final answers",
                            "provenance": "Descriptive session record; not cryptographic model-identity attestation",
                            "internalModelInvocation": False}, "events": [], "trace": []}

    def emit(value):
        print(json.dumps(scrub(value), ensure_ascii=False), flush=True)

    def save():
        record["trace"] = bridge.trace
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(scrub(record), indent=2, ensure_ascii=False) + "\n")

    try:
        await bridge.start()
        listing = {"event": "tools/list", "schemaHash": bridge.schema_hash, "tools": bridge.registry()}
        record["events"].append({"timestamp": time.time(), **listing})
        emit({"ready": True, "question": question, "readOnly": True, **listing})
        save()
        while True:
            line = await asyncio.to_thread(sys.stdin.readline)
            if not line:
                break
            try:
                command = json.loads(line)
                if not isinstance(command, dict):
                    raise PactError("COMMAND", "Supply one JSON object per line.")
                if command.get("finish") is True:
                    break
                if "final_answer" in command:
                    answer = command["final_answer"]
                    if not isinstance(answer, str) or len(answer) > 16000:
                        raise PactError("ANSWER", "Final answer must be a string of at most 16,000 characters.")
                    event = {"event": "external_assistant_answer", "timestamp": time.time(), "answer": answer}
                    record["events"].append(event)
                    emit({"recorded": True, **event})
                elif command.get("reconnect") == "fulfillment":
                    before = bridge.schema_hash
                    await bridge.reconnect("fulfillment")
                    event = {"event": "tools/list_after_reconnect", "timestamp": time.time(), "beforeHash": before,
                             "schemaHash": bridge.schema_hash, "tools": bridge.registry()}
                    record["events"].append(event)
                    emit(event)
                else:
                    server, name = command.get("server"), command.get("tool")
                    if server not in READS:
                        raise PactError("SERVER", "Choose the observed orders or fulfillment server.")
                    mapping = bridge.specs[server].get("tools", {})
                    operation = next((op for op, spec in mapping.items()
                                      if (spec if isinstance(spec, str) else spec["name"]) == name), None)
                    if operation not in READS[server] and operation != "list_reservations":
                        raise PactError("READ_ONLY", "The external assistant session exposes inspection only. Approve changes in the workbench.")
                    args = command.get("arguments", {})
                    if not isinstance(args, dict):
                        raise PactError("ARGUMENTS", "Tool arguments must be an object.")
                    event = {"event": "external_assistant_tool_request", "timestamp": time.time(), "server": server,
                             "tool": name, "arguments": args, "intent": command.get("intent", "External assistant selected this tool")}
                    record["events"].append(event)
                    result = await bridge.call(server, operation, args, intent=event["intent"])
                    emit({"event": "tools/call_result", "server": server, "tool": name, "result": result,
                          "traceSequence": bridge.trace[-1]["sequence"]})
            except Exception as error:
                event = {"event": "error", "timestamp": time.time(), "code": getattr(error, "code", "COMMAND_ERROR"), "message": scrub(str(error))[:700]}
                record["events"].append(event)
                emit(event)
            save()
    finally:
        record["metadata"]["finishedAt"] = time.time()
        save()
        await bridge.close()
        emit({"finished": True, "toolCalls": len(bridge.trace), "evidence": str(output.relative_to(ROOT))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--question", default="Which paid orders will miss their delivery promise, and which can be rescued within ₹600?")
    parser.add_argument("--out", default="evidence/external-agent-session.json")
    args = parser.parse_args()
    output = (ROOT / args.out).resolve()
    if not output.is_relative_to(ROOT / "evidence") or output.suffix != ".json":
        parser.error("Output must be a JSON file within evidence/.")
    asyncio.run(session(args.question, output))


if __name__ == "__main__":
    main()
