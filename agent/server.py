"""Local PACT workbench API. Business operations use generated MCP tools."""
from __future__ import annotations

import argparse
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .mcp_bridge import PactError, scrub
from .orchestrator import Operator

ROOT = Path(__file__).resolve().parents[1]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Analyze(StrictModel):
    question: str = "late_paid_orders"
    budget: int = Field(default=600, ge=0, le=10000)


class Plan(StrictModel):
    order_id: str | None = Field(default=None, max_length=80)
    budget: int = Field(default=600, ge=0, le=10000)


class Approve(StrictModel):
    plan_id: str = Field(max_length=80)
    plan_hash: str = Field(min_length=64, max_length=64)
    confirmed: bool


class Execute(StrictModel):
    plan_id: str = Field(max_length=80)
    approval_id: str = Field(max_length=80)
    failAfterStep: int | None = None


class Confirm(StrictModel):
    confirmed: bool


def create_app(operator=None):
    op = operator or Operator(ROOT)
    ready = False
    startup_error = None

    @asynccontextmanager
    async def lifespan(app):
        nonlocal ready, startup_error
        try:
            await op.start()
            ready = True
        except Exception as error:
            startup_error = error
        yield
        await op.close()

    app = FastAPI(title="PACT local operator", lifespan=lifespan)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("origin")
            allowed = {request.headers.get("host", ""), request.headers.get("x-forwarded-host", "")}
            if origin and urlparse(origin).netloc not in allowed:
                return JSONResponse({"ok": False, "error": {"code": "ORIGIN_REJECTED", "message": "Use the same-origin workbench to review this action."}}, status_code=403)
            if int(request.headers.get("content-length", "0") or "0") > 12000:
                return JSONResponse({"ok": False, "error": {"code": "BODY_TOO_LARGE", "message": "Request body exceeds the operator limit."}}, status_code=413)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(PactError)
    async def pact_error(request, error):
        return JSONResponse({"ok": False, "error": {"code": error.code, "message": scrub(error.message)}}, status_code=error.status)

    async def connected():
        nonlocal ready, startup_error
        if not ready:
            async with op.lock:
                if not ready:
                    await op.close()
                    try:
                        await op.start()
                        ready = True
                    except Exception as error:
                        startup_error = error
                        raise PactError("CONNECTION_UNAVAILABLE", scrub(str(error)), 503)
        return op

    @app.get("/api/health")
    async def health():
        return {"ok": True, "connected": ready, "mode": "live-local", "plannerMode": "guided", "synthetic": True}

    @app.get("/api/state")
    async def state():
        return {"ok": True, **await (await connected()).state()}

    @app.post("/api/analyze")
    async def analyze(body: Analyze):
        return {"ok": True, **await (await connected()).analyze(body.question, body.budget)}

    @app.post("/api/plan")
    async def plan(body: Plan):
        return {"ok": True, **await (await connected()).plan(body.order_id, body.budget)}

    @app.post("/api/approve")
    async def approve(body: Approve):
        return {"ok": True, **await (await connected()).approve(body.plan_id, body.plan_hash, body.confirmed)}

    @app.post("/api/execute")
    async def execute(body: Execute):
        return {"ok": True, **await (await connected()).execute(body.plan_id, body.approval_id, body.failAfterStep)}

    @app.post("/api/reset")
    async def reset(body: Confirm):
        return {"ok": True, **await (await connected()).reset(body.confirmed)}

    @app.post("/api/discover")
    async def discover(body: Confirm):
        return {"ok": True, **await (await connected()).discover(body.confirmed)}

    @app.get("/api/evidence")
    async def evidence():
        current = await connected()
        return JSONResponse({"ok": True, **current.evidence()}, headers={"Content-Disposition": 'attachment; filename="pact-evidence.json"'})

    if (ROOT / "evidence").exists():
        app.mount("/evidence", StaticFiles(directory=ROOT / "evidence"), name="evidence")
    if (ROOT / "web").exists():
        app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="workbench")
    return app


def main():
    parser = argparse.ArgumentParser(description="PACT local workbench server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", os.environ.get("PACT_PORT", "8789"))))
    args = parser.parse_args()
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
