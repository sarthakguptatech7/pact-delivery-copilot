"""Bounded stdio MCP clients. Each worker owns its transport's async lifetime."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class PactError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: ("[redacted]" if re.search(r"secret|password|api.?key|approval_token|access_token", key, re.I)
                      else scrub(item)) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"[A-Za-z0-9_-]{80,}\.[A-Za-z0-9_-]{40,}", "[redacted approval proof]", value)
        for name in ("PACT_APPROVAL_SECRET", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "SYNAPSE_API_KEY"):
            secret = os.environ.get(name)
            if secret:
                value = value.replace(secret, "[redacted]")
    return value


class _ServiceWorker:
    def __init__(self, name: str, spec: dict, root: Path):
        self.name, self.spec, self.root = name, spec, root
        self.queue: asyncio.Queue = asyncio.Queue()
        self.tools: list[dict] = []
        self.task = None
        self.ready = None

    async def start(self):
        self.ready = asyncio.get_running_loop().create_future()
        self.task = asyncio.create_task(self._run(), name=f"pact-mcp-{self.name}")
        await asyncio.wait_for(asyncio.shield(self.ready), timeout=30)

    async def _run(self):
        try:
            # MCP subprocesses get only explicit transport config and safe Python paths.
            # The approval signing secret belongs to the operator and service processes.
            safe_env = {key: val for key, val in self.spec.get("env", {}).items()
                        if not re.search(r"secret|password|api.?key|token", key, re.I)}
            safe_env["PYTHONUNBUFFERED"] = "1"
            for key in ("PYTHONPATH", "VIRTUAL_ENV"):
                if os.environ.get(key):
                    safe_env[key] = os.environ[key]
            args = [str(self.root / arg) if not Path(arg).is_absolute() and arg.endswith(".py") else arg
                    for arg in self.spec.get("args", [])]
            command = self.spec["command"]
            if command in ("python", "python3") and (self.root / ".venv/bin/python").exists():
                command = str(self.root / ".venv/bin/python")
            params = StdioServerParameters(command=command, args=args,
                                           cwd=str(self.root / self.spec.get("cwd", ".")), env=safe_env)
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=25)) as session:
                    await session.initialize()
                    listing = await session.list_tools()
                    self.tools = [tool.model_dump(mode="json", exclude_none=True) for tool in listing.tools]
                    self.ready.set_result(True)
                    while True:
                        item = await self.queue.get()
                        if item is None:
                            break
                        name, arguments, future = item
                        try:
                            result = await session.call_tool(name, arguments=arguments)
                            value = result.model_dump(mode="json", exclude_none=True)
                            if not future.done():
                                future.set_result(value)
                        except Exception as error:
                            if not future.done():
                                future.set_exception(PactError("MCP_TRANSPORT", f"{self.name} tool transport failed; inspect state before retrying.", 502))
        except Exception as error:
            if self.ready and not self.ready.done():
                self.ready.set_exception(PactError("MCP_UNAVAILABLE", f"Could not start {self.name} generated MCP server: {scrub(str(error))[:200]}", 503))
            while not self.queue.empty():
                item = self.queue.get_nowait()
                if item is not None and not item[2].done():
                    item[2].set_exception(PactError("MCP_UNAVAILABLE", f"{self.name} MCP connection closed.", 503))

    async def call(self, name: str, arguments: dict):
        if not self.task or self.task.done():
            raise PactError("MCP_UNAVAILABLE", f"{self.name} MCP server is unavailable.", 503)
        future = asyncio.get_running_loop().create_future()
        await self.queue.put((name, arguments, future))
        return await asyncio.wait_for(asyncio.shield(future), timeout=30)

    async def close(self):
        if self.task and not self.task.done():
            await self.queue.put(None)
            await self.task


class MCPBridge:
    def __init__(self, root: Path, manifest: str = "services/mcp_manifest.json"):
        self.root, self.manifest = root, root / manifest
        self.workers: dict[str, _ServiceWorker] = {}
        self.specs: dict = {}
        self.trace: list[dict] = []
        self.initial_tool_names: set[str] = set()
        self._sequence = 0

    def _load(self):
        if not self.manifest.exists():
            raise PactError("MCP_NOT_BUILT", "Build the two Synapse MCP servers before starting PACT.", 503)
        obj = json.loads(self.manifest.read_text())
        self.specs = obj.get("services", obj)

    async def start(self):
        self._load()
        for name in ("orders", "fulfillment"):
            worker = _ServiceWorker(name, self.specs[name], self.root)
            await worker.start()
            self.workers[name] = worker
        self.initial_tool_names = {f"{entry['system']}:{entry['name']}" for entry in self.registry()}

    async def close(self):
        for worker in self.workers.values():
            await worker.close()

    async def reconnect(self, service: str):
        await self.workers[service].close()
        self._load()
        worker = _ServiceWorker(service, self.specs[service], self.root)
        await worker.start()
        self.workers[service] = worker

    def registry(self):
        return [{"name": tool["name"], "system": name, "description": tool.get("description", ""),
                 "inputSchema": tool.get("inputSchema", {}),
                 "isNew": bool(self.initial_tool_names) and f"{name}:{tool['name']}" not in self.initial_tool_names}
                for name, worker in self.workers.items() for tool in worker.tools]

    @property
    def schema_hash(self):
        return digest(sorted(self.registry(), key=lambda item: (item["system"], item["name"])))

    def has(self, service: str, operation: str):
        return operation in self.specs.get(service, {}).get("tools", {})

    def _bind(self, service: str, operation: str, arguments: dict):
        mapping = self.specs[service].get("tools", {}).get(operation)
        if not mapping:
            raise PactError("TOOL_UNAVAILABLE", f"{service}.{operation} is absent from the current generated tool registry.", 409)
        name = mapping if isinstance(mapping, str) else mapping["name"]
        tool = next((tool for tool in self.workers[service].tools if tool["name"] == name), None)
        if not tool:
            raise PactError("STALE_TOOL_REGISTRY", f"Generated tool {service}.{name} is not connected.", 409)
        schema = tool.get("inputSchema", {})
        properties = schema.get("properties", {})
        bound = {key: value for key, value in arguments.items() if key in properties}
        unmatched = {key: value for key, value in arguments.items() if key not in properties}
        for body_key in ("body", "request_body", "json_body", "payload"):
            if body_key in properties and body_key not in bound:
                bound[body_key] = unmatched
                unmatched = {}
                break
        if unmatched or any(key not in bound for key in schema.get("required", [])):
            raise PactError("MCP_SCHEMA_MISMATCH", f"Arguments do not match the generated schema for {service}.{name}.", 500)
        return name, bound

    @staticmethod
    def unwrap(raw: dict):
        if raw.get("isError"):
            chunks = [part.get("text", "") for part in raw.get("content", []) if part.get("type") == "text"]
            message = " ".join(chunks)
            raise PactError("MCP_TOOL_ERROR", scrub(message)[:600] or "The generated MCP tool reported an error.", 502)
        value = raw.get("structuredContent")
        if value is None:
            chunks = [part.get("text", "") for part in raw.get("content", []) if part.get("type") == "text"]
            if len(chunks) != 1:
                raise PactError("MCP_RESULT_SCHEMA", "The MCP result did not contain one JSON document.", 502)
            try:
                value = json.loads(chunks[0])
            except json.JSONDecodeError:
                raise PactError("MCP_RESULT_SCHEMA", "The MCP result was not JSON.", 502)
        # FastMCP can wrap non-object returns in a result field.
        if isinstance(value, dict) and set(value) == {"result"}:
            value = value["result"]
        if not isinstance(value, dict):
            raise PactError("MCP_RESULT_SCHEMA", "The MCP result was not an object.", 502)
        if value.get("error") or isinstance(value.get("status_code"), int) and value["status_code"] >= 400:
            raise PactError("SERVICE_REJECTED", scrub(canonical(value))[:600], 409)
        return value

    async def call(self, service: str, operation: str, arguments: dict | None = None, *, intent: str = "guided workflow"):
        name, bound = self._bind(service, operation, arguments or {})
        self._sequence += 1
        record = {"sequence": self._sequence, "timestamp": time.time(), "system": service,
                  "operation": operation, "tool": name, "arguments": scrub(bound), "intent": intent,
                  "transport": "MCP stdio", "schemaHash": self.schema_hash}
        started = time.monotonic()
        try:
            raw = await self.workers[service].call(name, bound)
            record["rawResult"] = scrub(raw)
            value = self.unwrap(raw)
            record["ok"] = True
            return value
        except Exception as error:
            record["ok"] = False
            record["error"] = {"code": getattr(error, "code", "MCP_ERROR"), "message": scrub(str(error))[:600]}
            raise
        finally:
            record["elapsedMs"] = round((time.monotonic() - started) * 1000, 2)
            self.trace.append(record)
