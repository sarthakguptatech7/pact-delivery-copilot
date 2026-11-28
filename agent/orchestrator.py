"""Reviewed, deterministic recovery workflow over the generated MCP boundary."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx

from .ledger import Ledger
from .mcp_bridge import MCPBridge, PactError, digest, scrub
from .planner import at_risk, facts_hash, portfolio, rows


def completion_verified(plan, execution, before, after):
    """Check the already-fetched state, independently of successful write responses."""
    orders = {row["order_id"]: row for row in after["orders"]}
    reservations = {step["orderId"]: step["reservationId"] for step in execution["steps"] if step["action"] == "reserve"}
    expected_stock = {(row["warehouse_id"], row["sku"]): row["available"] for row in before["inventory"]}
    for item in plan["selection"]:
        order, route = item["order"], item["route"]
        current = orders.get(order["order_id"], {})
        recovery = current.get("recovery") or {}
        if (current.get("status") != "recovery_booked" or current.get("version", 0) < order["version"] + 1
                or recovery.get("route_id") != route["route_id"]
                or recovery.get("approval_id") != execution["approvalId"]
                or recovery.get("reservation_id") != reservations.get(order["order_id"])):
            return False
        key = (route["warehouse_id"], order["sku"])
        expected_stock[key] -= order["quantity"]
    actual_stock = {(row["warehouse_id"], row["sku"]): row["available"] for row in after["inventory"]}
    return expected_stock == actual_stock


class Operator:
    def __init__(self, root: Path, bridge=None, ledger=None, secret=None):
        self.root = root
        self.bridge = bridge or MCPBridge(root)
        self.ledger = ledger or Ledger(root / "data" / "operator.sqlite3")
        self.secret = secret if secret is not None else os.environ.get("PACT_APPROVAL_SECRET", "")
        self.lock = asyncio.Lock()
        self.analysis = None

    async def start(self):
        await self.bridge.start()

    async def close(self):
        await self.bridge.close()

    async def snapshot(self, intent="Read both systems for reviewed recovery"):
        operations = [("orders", "list_orders"), ("fulfillment", "list_shipments"),
                      ("fulfillment", "list_inventory"), ("fulfillment", "list_routes")]
        if self.bridge.has("fulfillment", "carrier_alerts"):
            operations.append(("fulfillment", "carrier_alerts"))
        responses = await asyncio.gather(*(self.bridge.call(service, op, intent=intent) for service, op in operations))
        snapshot = {"as_of": responses[0]["as_of"], "currency": responses[0].get("currency", "INR"),
                    "orders": responses[0]["orders"], "shipments": responses[1]["shipments"],
                    "inventory": responses[2]["inventory"], "routes": responses[3]["routes"],
                    "alerts": responses[4]["alerts"] if len(responses) > 4 else [],
                    "alertsDiscovered": len(responses) > 4, "schemaHash": self.bridge.schema_hash}
        return snapshot

    async def state(self, snapshot=None):
        snapshot = snapshot or await self.snapshot()
        registry = self.bridge.registry()
        solution = portfolio(snapshot, 600)
        return {"scenario": {"label": "Fictional India delivery desk", "clock": snapshot["as_of"], "currency": "INR", "synthetic": True},
                "plannerMode": "guided", "mode": "live-local", "schemaHash": self.bridge.schema_hash,
                "systems": [{"id": name, "label": label, "status": "connected", "toolCount": sum(item["system"] == name for item in registry)}
                            for name, label in (("orders", "Orders"), ("fulfillment", "Fulfillment"))],
                "orders": rows(snapshot, solution), "toolRegistry": registry, "audit": self.ledger.events(),
                "analysis": self.analysis, "lastExecution": self.ledger.last_execution(),
                "discoveryAvailable": not snapshot["alertsDiscovered"], "alerts": snapshot["alerts"],
                "approvalProtection": "service-verified HMAC" if self.secret else "unavailable"}

    async def analyze(self, question, budget=600, intent=None):
        if question not in ("late_paid_orders", "rescue_under_budget"):
            raise PactError("UNKNOWN_QUESTION", "Choose one of the two demonstrated cross-system questions.")
        start = len(self.bridge.trace)
        snapshot = await self.snapshot(intent or f"Guided question: {question}")
        solution = portfolio(snapshot, budget)
        risk = at_risk(snapshot)
        risk_value = sum(order["value_inr"] for order in risk)
        if question == "late_paid_orders":
            answer = f"{len(risk)} paid orders are forecast to miss their promise, placing ₹{risk_value:,} of order value at risk. This joins payment and promise data from Orders with actual shipment ETAs from Fulfillment."
        else:
            chosen = ", ".join(item["order"]["order_id"] for item in solution["selected"]) or "none"
            answer = f"Within ₹{budget:,}, recover {solution['count']} orders ({chosen}) for ₹{solution['cost']:,}, covering ₹{solution['value']:,} in order value. Selection respects stock, destination, delivery promise, cutoff and currently discovered carrier alerts."
        result = {"question": question, "answer": answer, "plannerMode": "guided", "synthetic": True,
                  "metrics": {"atRiskCount": len(risk), "revenueAtRisk": risk_value, "budget": budget,
                              "estimatedCost": solution["cost"], "rescuableCount": solution["count"], "rescuedValue": solution["value"]},
                  "orders": rows(snapshot, solution), "recommendedOrderIds": [item["order"]["order_id"] for item in solution["selected"]],
                  "evidence": [{"orderId": order["order_id"], "system": "orders + fulfillment", "tool": "list_orders + list_shipments",
                                "summary": f"Paid ₹{order['value_inr']:,}; promised {order['promised_at']}; shipment ETA {order['shipment']['estimated_delivery']}."} for order in risk],
                  "trace": self.bridge.trace[start:], "schemaHash": self.bridge.schema_hash,
                  "alertsDiscovered": snapshot["alertsDiscovered"], "blockedRoutes": solution["blockedRoutes"]}
        self.analysis = result
        self.ledger.audit("analysis", {"question": question, "metrics": result["metrics"], "schemaHash": result["schemaHash"]})
        return result

    async def plan(self, order_id=None, budget=600):
        snapshot = await self.snapshot("Prepare exact, reviewable recovery plan")
        solution = portfolio(snapshot, budget, order_id)
        versions = {(row["warehouse_id"], row["sku"]): row["version"] for row in snapshot["inventory"]}
        lines = []
        for item in solution["selected"]:
            order, route = item["order"], item["route"]
            key = (route["warehouse_id"], order["sku"])
            lines.append({"order_id": order["order_id"], "route_id": route["route_id"], "sku": order["sku"],
                          "quantity": order["quantity"], "expected_order_version": order["version"],
                          "expected_inventory_version": versions[key], "expected_route_version": route["version"],
                          "price_inr": route["price_inr"]})
            versions[key] += 1
        selected_ids = [line["order_id"] for line in lines]
        plan = {"id": "plan_" + uuid.uuid4().hex[:16], "createdAt": int(time.time()), "orderId": selected_ids[0] if selected_ids else order_id,
                "orderIds": selected_ids, "budget": budget, "cost": solution["cost"], "rescuedValue": solution["value"],
                "summary": f"Recover {len(lines)} orders for ₹{solution['cost']:,}; preserve ₹{solution['value']:,} in fictional order value.",
                "eligible": bool(lines), "plannerMode": "guided", "synthetic": True,
                "before": {"orders": [order for order in snapshot["orders"] if order["order_id"] in selected_ids], "inventory": snapshot["inventory"]},
                "after": {"orders": [{"order_id": line["order_id"], "status": "recovery_booked", "route_id": line["route_id"]} for line in lines],
                          "total_cost_inr": solution["cost"]},
                "steps": [{"label": f"{line['order_id']}: reserve → book → commit", "detail": f"Route {line['route_id']}; ₹{line['price_inr']}; quantity {line['quantity']}."} for line in lines],
                "warnings": ["Fictional sample data. Approval authorizes only this exact plan for 15 minutes.",
                             "If booking fails before commitment, the reserved stock is released.",
                             "A state or generated-tool change requires a new plan."],
                "factsHash": facts_hash(snapshot), "schemaHash": self.bridge.schema_hash,
                "approvalLines": lines, "selection": solution["selected"]}
        plan["hash"] = digest(plan)
        self.ledger.save_plan(plan)
        self.ledger.audit("plan_prepared", {"planId": plan["id"], "planHash": plan["hash"], "cost": plan["cost"], "orders": selected_ids})
        return {"plan": plan}

    async def approve(self, plan_id, plan_hash, confirmed):
        async with self.lock:
            plan = self.ledger.plan(plan_id)
            fresh = await self.snapshot("Check plan versions before approval")
            self._assert_current(plan, fresh)
            receipt = self.ledger.approve(plan, plan_hash, confirmed, self.secret)
            self.ledger.audit("plan_approved", receipt)
            return {"approval": receipt}

    def _assert_current(self, plan, fresh):
        unsealed = {key: value for key, value in plan.items() if key != "hash"}
        if digest(unsealed) != plan["hash"]:
            raise PactError("PLAN_TAMPERED", "The stored plan no longer matches its reviewed hash.", 409)
        if plan["schemaHash"] != self.bridge.schema_hash or plan["factsHash"] != facts_hash(fresh):
            raise PactError("STALE_PLAN", "The systems or tool schema changed. Prepare and approve a fresh plan.", 409)

    async def execute(self, plan_id, approval_id, fail_after_step=None):
        if fail_after_step not in (None, 1):
            raise PactError("INVALID_FAILURE_SCENARIO", "Only the explicit first-reservation conflict demonstration is supported.")
        async with self.lock:
            plan = self.ledger.plan(plan_id)
            approval, previous = self.ledger.begin(plan_id, approval_id)
            if previous:
                return {"execution": previous, "state": await self.state()}
            start = len(self.bridge.trace)
            execution = {"id": "run_" + uuid.uuid4().hex[:16], "planId": plan_id, "approvalId": approval_id,
                         "planHash": plan["hash"], "status": "running", "steps": [], "synthetic": True,
                         "injectedFailure": "booking_approval_scope_rejection" if fail_after_step == 1 else None,
                         "startedAt": time.time(), "completedOrderIds": []}
            try:
                before = await self.snapshot("Validate approved plan immediately before execution")
                execution["before"] = before
                self._assert_current(plan, before)
                for index, line in enumerate(plan["approvalLines"]):
                    common = {"approval_id": approval_id, "approval_token": approval["token"]}
                    key = f"{approval_id}:{line['order_id']}"
                    result = await self.bridge.call("fulfillment", "reserve", {
                        "order_id": line["order_id"], "route_id": line["route_id"], "sku": line["sku"], "quantity": line["quantity"],
                        "expected_inventory_version": line["expected_inventory_version"], "expected_route_version": line["expected_route_version"],
                        "idempotency_key": key + ":reserve", **common}, intent="Execute only the signed, reviewed reservation")
                    reservation = result["reservation"]
                    execution["steps"].append({"action": "reserve", "orderId": line["order_id"], "reservationId": reservation["reservation_id"], "status": "completed"})
                    repaired = False
                    try:
                        expected = line["expected_order_version"] + (1 if fail_after_step == 1 and index == 0 else 0)
                        await self.bridge.call("orders", "repair", {"order_id": line["order_id"], "expected_version": expected,
                            "reservation_id": reservation["reservation_id"], "route_id": line["route_id"],
                            "idempotency_key": key + ":repair", **common},
                            intent="Injected booking rejection: expected version deliberately differs from the signed scope" if expected != line["expected_order_version"] else "Book the approved recovery with an order version guard")
                        repaired = True
                    except Exception as repair_error:
                        current = await self.bridge.call("orders", "get_order", {"order_id": line["order_id"]}, intent="Inspect actual booking state after a rejected or ambiguous write")
                        recovery = current["order"].get("recovery")
                        if recovery and recovery.get("reservation_id") == reservation["reservation_id"]:
                            repaired = True
                            execution["steps"].append({"action": "repair_readback", "orderId": line["order_id"], "status": "confirmed_after_error"})
                        elif not recovery:
                            released = await self.bridge.call("fulfillment", "release", {"reservation_id": reservation["reservation_id"],
                                "expected_version": reservation["version"], "idempotency_key": key + ":release", **common},
                                intent="Compensate the failed booking by restoring only this reservation's stock")
                            if released["reservation"]["status"] != "released":
                                raise PactError("COMPENSATION_UNVERIFIED", "Reservation release was not confirmed.", 502)
                            execution["steps"].append({"action": "release", "orderId": line["order_id"], "reservationId": reservation["reservation_id"], "status": "completed"})
                            execution["status"] = "rolled_back" if not execution["completedOrderIds"] else "partially_completed"
                            execution["message"] = "Booking was rejected. The real reservation was released and its stock restored." if not execution["completedOrderIds"] else "Earlier bookings remain committed; the failed booking's reservation was released."
                            execution["error"] = {"code": getattr(repair_error, "code", "BOOKING_FAILED"), "message": scrub(str(repair_error))[:600]}
                            break
                        else:
                            raise PactError("BOOKING_AMBIGUOUS", "The order now references a different recovery; manual inspection is required before releasing anything.", 409)
                    if repaired:
                        execution["steps"].append({"action": "repair", "orderId": line["order_id"], "status": "completed"})
                        committed = await self.bridge.call("fulfillment", "commit", {"reservation_id": reservation["reservation_id"],
                            "expected_version": reservation["version"], "idempotency_key": key + ":commit", **common},
                            intent="Commit the reservation after verified order booking")
                        if committed["reservation"]["status"] != "committed":
                            raise PactError("COMMIT_UNVERIFIED", "Booking exists but reservation commitment is unverified.", 502)
                        execution["steps"].append({"action": "commit", "orderId": line["order_id"], "status": "completed"})
                        execution["completedOrderIds"].append(line["order_id"])
                if execution["status"] == "running":
                    execution["status"] = "completed"
                    execution["message"] = f"{len(execution['completedOrderIds'])} reviewed recoveries booked and committed through the generated MCP tools."
            except Exception as error:
                execution["status"] = "blocked" if getattr(error, "code", "") in ("STALE_PLAN", "PLAN_TAMPERED") else "needs_attention"
                execution["message"] = scrub(str(error))[:600]
                execution["error"] = {"code": getattr(error, "code", "EXECUTION_FAILED"), "message": execution["message"]}
            try:
                after = await self.snapshot("Read back both systems after the attempted recovery")
                execution["after"] = after
                if execution["status"] == "completed":
                    execution["completionVerified"] = completion_verified(plan, execution, execution["before"], after)
                    if not execution["completionVerified"]:
                        execution["status"] = "needs_attention"
                        execution["message"] = "Write responses completed, but final order/route/reservation references or stock counts differ from the approved plan. Inspect before retrying."
                if execution["status"] == "rolled_back":
                    counts = lambda snap: {(r["warehouse_id"], r["sku"]): r["available"] for r in snap["inventory"]}
                    execution["compensationVerified"] = counts(execution["before"]) == counts(after) and execution["before"]["orders"] == after["orders"]
                    if not execution["compensationVerified"]:
                        execution["status"] = "needs_attention"
                        execution["message"] = "Release returned successfully, but readback did not prove full stock/order restoration."
            except Exception as error:
                after = None
                execution["readbackError"] = scrub(str(error))[:600]
                execution["status"] = "needs_attention"
            execution["finishedAt"] = time.time()
            execution["trace"] = self.bridge.trace[start:]
            self.ledger.finish(approval_id, execution)
            self.ledger.audit("execution", {"status": execution["status"], "planId": plan_id, "approvalId": approval_id,
                                            "orders": execution["completedOrderIds"], "injectedFailure": execution["injectedFailure"]})
            self.analysis = None
            return {"execution": execution, "state": await self.state(after) if after else None}

    async def reset(self, confirmed):
        if confirmed is not True:
            raise PactError("CONFIRMATION_REQUIRED", "Confirm reset of the fictional sample databases.")
        async with self.lock:
            async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
                for url in ("http://127.0.0.1:8011", "http://127.0.0.1:8012"):
                    response = await client.post(url + "/demo/reset", json={"confirmation": "RESET_FICTIONAL_FIXTURES"})
                    response.raise_for_status()
            self.ledger.reset()
            self.analysis = None
            self.ledger.audit("fixture_reset", {"transport": "local maintenance HTTP", "note": "This administrative fixture reset is not represented as an MCP call."})
            return {"state": await self.state()}

    async def discover(self, confirmed):
        if confirmed is not True:
            raise PactError("CONFIRMATION_REQUIRED", "Confirm adding the demo carrier-alert endpoint and rebuilding its generated server.")
        async with self.lock:
            before_hash = self.bridge.schema_hash
            before_names = {(tool["system"], tool["name"]) for tool in self.bridge.registry()}
            script = self.root / "scripts" / "discover-carrier-alerts.py"
            if not script.exists():
                raise PactError("DISCOVERY_UNAVAILABLE", "The verified discovery script is unavailable.", 503)
            process = await asyncio.create_subprocess_exec(sys.executable, str(script), cwd=self.root,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=120)
            except asyncio.TimeoutError:
                process.kill()
                await process.communicate()
                raise PactError("DISCOVERY_TIMEOUT", "Synapse discovery exceeded the time limit.", 504)
            if process.returncode != 0:
                raise PactError("DISCOVERY_FAILED", scrub((stdout + stderr).decode(errors="replace"))[-1200:], 502)
            await self.bridge.reconnect("fulfillment")
            start = len(self.bridge.trace)
            snapshot = await self.snapshot("Use the newly discovered carrier-alert tool in the next cross-system answer")
            added = [tool for tool in self.bridge.registry() if (tool["system"], tool["name"]) not in before_names]
            result = {"status": "updated" if added else "already_available", "beforeHash": before_hash,
                      "afterHash": self.bridge.schema_hash, "addedTools": added, "alerts": snapshot["alerts"],
                      "buildLog": scrub(stdout.decode(errors="replace"))[-16000:], "trace": self.bridge.trace[start:]}
            if not self.bridge.has("fulfillment", "carrier_alerts"):
                raise PactError("DISCOVERY_UNVERIFIED", "Rebuild completed but the new carrier-alert tool was not available.", 502)
            self.analysis = None
            self.ledger.audit("discovery", {"beforeHash": before_hash, "afterHash": result["afterHash"], "addedTools": [item["name"] for item in added]})
            return {"discovery": result, "state": await self.state(snapshot)}

    def evidence(self):
        return scrub({"project": "PACT", "track": 3, "audience": "fictional sample data", "plannerMode": "guided",
                      "capturedAt": time.time(), "schemaHash": self.bridge.schema_hash,
                      "toolRegistry": self.bridge.registry(), "trace": self.bridge.trace,
                      "audit": self.ledger.events(), "lastExecution": self.ledger.last_execution(), "analysis": self.analysis})
