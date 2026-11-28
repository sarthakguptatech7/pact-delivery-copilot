"""Policy tests over captured fixture data; these are separate from live evidence."""
import base64
import copy
import json
import tempfile
import time
import unittest
from pathlib import Path

from agent.ledger import Ledger, token
from agent.mcp_bridge import PactError, digest, scrub, MCPBridge
from agent.orchestrator import Operator, completion_verified
from agent.planner import at_risk, facts_hash, portfolio

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    evidence = json.loads((ROOT / "evidence/mcp-smoke.json").read_text())
    calls = [call for service in evidence["services"].values() for call in service["calls"]]
    result = {"alerts": []}
    for call in calls:
        if call["tool"] in ("list_orders", "list_shipments", "list_inventory", "list_routes"):
            result.update(call["result"])
    return result


class PlannerTests(unittest.TestCase):
    def test_paid_late_join_excludes_unpaid_and_on_time(self):
        risk = at_risk(fixture())
        self.assertEqual([row["order_id"] for row in risk], ["O-1001", "O-1002", "O-1003", "O-1004", "O-1005"])
        self.assertEqual(sum(row["value_inr"] for row in risk), 15795)

    def test_budget_optimization_uses_value_not_cheapest_first(self):
        answer = portfolio(fixture(), 600)
        self.assertEqual([item["order"]["order_id"] for item in answer["selected"]], ["O-1003", "O-1004", "O-1005"])
        self.assertEqual((answer["cost"], answer["value"]), (600, 9297))

    def test_new_carrier_fact_changes_optimum(self):
        data = fixture()
        data["alerts"] = [{"active": True, "severity": "blocked", "affected_route_ids": ["R-02", "R-04"]}]
        answer = portfolio(data, 600)
        self.assertEqual([item["order"]["order_id"] for item in answer["selected"]], ["O-1001", "O-1005"])
        self.assertEqual((answer["cost"], answer["value"]), (480, 7498))

    def test_expired_dispatch_option_is_not_used(self):
        data = fixture()
        data["routes"] = [route for route in data["routes"] if route["route_id"] != "R-05"]
        answer = portfolio(data, 600, "O-1005")
        self.assertEqual(answer["count"], 0)

    def test_global_inventory_is_not_double_spent(self):
        data = fixture()
        first = copy.deepcopy(data["orders"][0])
        second = copy.deepcopy(first)
        first.update(order_id="A", value_inr=100)
        second.update(order_id="B", value_inr=200)
        data["orders"] = [first, second]
        data["shipments"] = [{"order_id": name, "estimated_delivery": "2026-12-01T12:00:00+05:30"} for name in ("A", "B")]
        for stock in data["inventory"]:
            if stock["sku"] == first["sku"]:
                stock["available"] = 1
        answer = portfolio(data, 600)
        self.assertEqual(answer["count"], 1)
        self.assertEqual(answer["selected"][0]["order"]["order_id"], "B")

    def test_bad_budgets_rejected_and_zero_is_empty(self):
        for budget in (-1, 10001, True, "600"):
            with self.assertRaises(PactError):
                portfolio(fixture(), budget)
        self.assertEqual(portfolio(fixture(), 0)["count"], 0)


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = Ledger(Path(self.temp.name) / "ledger.sqlite3")
        self.plan = {"id": "p1", "eligible": True, "budget": 600, "cost": 180,
                     "approvalLines": [{"order_id": "A", "route_id": "R", "price_inr": 180}]}
        self.plan["hash"] = digest(self.plan)
        self.ledger.save_plan(self.plan)

    def tearDown(self):
        self.temp.cleanup()

    def test_checkbox_and_exact_hash_are_both_required(self):
        for confirmed, supplied in ((False, self.plan["hash"]), (True, "0" * 64)):
            with self.assertRaises(PactError):
                self.ledger.approve(self.plan, supplied, confirmed, "x" * 32)

    def test_consumed_receipt_cannot_start_second_execution(self):
        approval = self.ledger.approve(self.plan, self.plan["hash"], True, "x" * 32)
        record, replay = self.ledger.begin("p1", approval["id"])
        self.assertIsNone(replay)
        self.assertIn("token", record)
        with self.assertRaises(PactError) as captured:
            self.ledger.begin("p1", approval["id"])
        self.assertEqual(captured.exception.code, "EXECUTION_PENDING")
        self.ledger.finish(approval["id"], {"id": "run", "status": "completed"})
        _, replay = self.ledger.begin("p1", approval["id"])
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["id"], "run")

    def test_expired_receipt_is_rejected(self):
        approval = self.ledger.approve(self.plan, self.plan["hash"], True, "x" * 32)
        with self.ledger.db() as db:
            db.execute("UPDATE approvals SET expires=?", (int(time.time()) - 1,))
        with self.assertRaises(PactError) as captured:
            self.ledger.begin("p1", approval["id"])
        self.assertEqual(captured.exception.code, "APPROVAL_EXPIRED")

    def test_plan_hash_and_fact_versions_block_stale_approval(self):
        data = fixture()
        fake = type("Bridge", (), {"schema_hash": "original"})()
        op = Operator(ROOT, bridge=fake, ledger=self.ledger, secret="x" * 32)
        plan = {"schemaHash": "original", "factsHash": facts_hash(data)}
        plan["hash"] = digest(plan)
        op._assert_current(plan, data)
        data["orders"][0]["version"] += 1
        with self.assertRaises(PactError) as captured:
            op._assert_current(plan, data)
        self.assertEqual(captured.exception.code, "STALE_PLAN")
        plan["cost"] = 0
        with self.assertRaises(PactError) as captured:
            op._assert_current(plan, data)
        self.assertEqual(captured.exception.code, "PLAN_TAMPERED")

    def test_secret_and_signed_proof_never_appear_in_export(self):
        proof = token({"v": 1, "approval_id": "approval", "orders": [{"order_id": "A", "description": "test" * 40}]}, "x" * 32)
        value = scrub({"approval_token": proof, "rawError": 'Validation error input="' + proof + '"', "nested": {"api_key": "private"}})
        rendered = json.dumps(value)
        self.assertNotIn(proof, rendered)
        self.assertNotIn("private", rendered)

    def test_mcp_errors_never_become_successful_business_results(self):
        with self.assertRaises(PactError):
            MCPBridge.unwrap({"isError": True, "content": [{"type": "text", "text": "HTTP 409"}]})
        with self.assertRaises(PactError):
            MCPBridge.unwrap({"content": [{"type": "text", "text": "not json"}]})

    def test_completed_run_requires_consistent_readback(self):
        evidence = json.loads((ROOT / "evidence/verified-session.json").read_text())
        plan = evidence["states"]["completed"]["plan"]
        execution = evidence["runs"]["execution"]["execution"]
        self.assertTrue(completion_verified(plan, execution, execution["before"], execution["after"]))
        changed = copy.deepcopy(execution["after"])
        row = next(order for order in changed["orders"] if order["order_id"] == "O-1001")
        row["recovery"]["route_id"] = "UNEXPECTED"
        self.assertFalse(completion_verified(plan, execution, execution["before"], changed))


if __name__ == "__main__":
    unittest.main()
