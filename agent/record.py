"""Run the explicitly approved fictional integration and save reviewable evidence."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import time
from pathlib import Path

from .mcp_bridge import PactError, scrub
from .orchestrator import Operator

ROOT = Path(__file__).resolve().parents[1]


async def record(output):
    operator = Operator(ROOT)
    evidence = {"metadata": {"project": "PACT", "track": 3, "synthetic": True,
                             "mode": "recorded-live-MCP", "capturedAt": time.time(), "transport": "MCP stdio",
                             "plannerMode": "guided", "internalModelInvocation": False,
                             "approvalActor": "Coding assistant ran an explicitly authorized fictional integration demonstration",
                             "disclaimer": "These are actual API/MCP operations on fictional sample applications, not customer outcomes."},
                "states": {}, "runs": {}}

    def checkpoint():
        evidence["trace"] = operator.bridge.trace
        evidence["audit"] = operator.ledger.events()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(scrub(evidence), indent=2, ensure_ascii=False) + "\n")

    try:
        await operator.start()
        await operator.reset(True)
        if operator.bridge.has("fulfillment", "carrier_alerts"):
            raise PactError("ALREADY_DISCOVERED", "Record from the baseline before the carrier-alert endpoint is introduced.")
        evidence["states"]["initial"] = await operator.state()
        q1 = await operator.analyze("late_paid_orders")
        assert q1["metrics"]["atRiskCount"] == 5 and q1["metrics"]["revenueAtRisk"] == 15795
        evidence["runs"]["q1"] = q1
        evidence["states"]["risk"] = await operator.state()
        q2 = await operator.analyze("rescue_under_budget", 600)
        assert q2["metrics"]["estimatedCost"] == 600 and q2["metrics"]["rescuedValue"] == 9297
        evidence["runs"]["q2"] = q2
        prepared = await operator.plan(budget=600)
        plan = prepared["plan"]
        evidence["runs"]["plan"] = prepared
        evidence["states"]["plan"] = {**await operator.state(), "plan": plan}
        checkpoint()
        approved = await operator.approve(plan["id"], plan["hash"], True)
        failure = await operator.execute(plan["id"], approved["approval"]["id"], 1)
        evidence["runs"]["failure"] = failure
        evidence["states"]["failure"] = {**failure["state"], "plan": plan}
        assert failure["execution"]["status"] == "rolled_back" and failure["execution"]["compensationVerified"] is True
        replay = await operator.execute(plan["id"], approved["approval"]["id"], 1)
        assert replay["execution"]["replayed"] is True
        evidence["runs"]["idempotentReplay"] = {"replayed": True, "executionId": replay["execution"]["id"]}
        checkpoint()
        # A fresh but unexecuted plan must become stale when the schema changes.
        stale = (await operator.plan())["plan"]
        discovery = await operator.discover(True)
        evidence["runs"]["discovery"] = discovery
        assert discovery["discovery"]["beforeHash"] != discovery["discovery"]["afterHash"]
        assert any("carrier" in tool["name"] for tool in discovery["discovery"]["addedTools"])
        try:
            await operator.approve(stale["id"], stale["hash"], True)
            raise AssertionError("Stale plan was approved")
        except PactError as error:
            assert error.code == "STALE_PLAN"
            evidence["runs"]["staleApprovalRejected"] = {"code": error.code, "message": error.message}
        refreshed = await operator.analyze("rescue_under_budget", 600)
        assert refreshed["metrics"]["estimatedCost"] == 480 and refreshed["metrics"]["rescuedValue"] == 7498
        evidence["runs"]["refreshed"] = refreshed
        evidence["states"]["afterDiscovery"] = await operator.state()
        checkpoint()
        updated = (await operator.plan())["plan"]
        approved = await operator.approve(updated["id"], updated["hash"], True)
        execution = await operator.execute(updated["id"], approved["approval"]["id"])
        evidence["runs"]["execution"] = execution
        evidence["states"]["completed"] = {**execution["state"], "plan": updated}
        assert execution["execution"]["status"] == "completed"
        assert execution["execution"]["completedOrderIds"] == ["O-1001", "O-1005"]
        evidence["metadata"]["status"] = "verified"
        evidence["metadata"]["finishedAt"] = time.time()
        evidence["metadata"]["generationEvidence"] = [
            {"path": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in sorted((ROOT / "evidence").glob("synapse-*.json"))]
        checkpoint()
        print(json.dumps({"ok": True, "evidence": str(output.relative_to(ROOT)), "mcpCalls": len(operator.bridge.trace),
                          "initialRescuedValue": 9297, "refreshedRescuedValue": 7498,
                          "compensationVerified": True, "completedOrderIds": ["O-1001", "O-1005"]}), flush=True)
    except Exception as error:
        evidence["metadata"]["status"] = "failed"
        evidence["failure"] = {"code": getattr(error, "code", "ASSERTION"), "message": scrub(str(error))}
        checkpoint()
        raise
    finally:
        await operator.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve-demo", action="store_true", help="Authorize mutations of the fictional local sample databases")
    parser.add_argument("--out", default="evidence/verified-session.json")
    args = parser.parse_args()
    if not args.approve_demo:
        parser.error("Pass --approve-demo to authorize this fictional integration demonstration.")
    output = (ROOT / args.out).resolve()
    if not output.is_relative_to(ROOT / "evidence") or output.suffix != ".json":
        parser.error("Output must be a JSON file under evidence/.")
    asyncio.run(record(output))


if __name__ == "__main__":
    main()
