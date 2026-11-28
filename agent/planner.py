"""Transparent deterministic portfolio selection; this module does not call an LLM."""
from __future__ import annotations

from datetime import datetime
from .mcp_bridge import PactError, digest


def date(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def at_risk(snapshot):
    shipments = {item["order_id"]: item for item in snapshot["shipments"]}
    result = []
    for order in snapshot["orders"]:
        shipment = shipments.get(order["order_id"])
        if (shipment and order["payment_status"] == "paid" and not order.get("recovery")
                and order["status"] != "recovery_booked"
                and date(shipment["estimated_delivery"]) > date(order["promised_at"])):
            result.append({**order, "shipment": shipment})
    return sorted(result, key=lambda row: row["order_id"])


def portfolio(snapshot, budget=600, only_order=None):
    if type(budget) is not int or not 0 <= budget <= 10000:
        raise PactError("INVALID_BUDGET", "Budget must be an integer from 0 to 10,000 INR.")
    orders = [order for order in at_risk(snapshot) if not only_order or order["order_id"] == only_order]
    if len(orders) > 15:
        raise PactError("PLANNING_LIMIT", "This bounded demonstration supports at most 15 at-risk orders.")
    now = date(snapshot["as_of"])
    stock = {(row["warehouse_id"], row["sku"]): row for row in snapshot["inventory"]}
    available = {key: row["available"] for key, row in stock.items()}
    blocked_routes = {route_id for alert in snapshot.get("alerts", []) if alert.get("active") and alert.get("severity") == "blocked"
                      for route_id in alert.get("affected_route_ids", [])}
    options = []
    for order in orders:
        routes = []
        for route in snapshot["routes"]:
            key = (route["warehouse_id"], order["sku"])
            if (route["active"] and route["route_id"] not in blocked_routes
                    and route["destination"].casefold() == order["city"].casefold()
                    and date(route["cutoff_at"]) > now
                    and date(route["estimated_delivery"]) <= date(order["promised_at"])
                    and available.get(key, 0) >= order["quantity"]):
                routes.append({"order": order, "route": route, "inventory": stock[key]})
        options.append(sorted(routes, key=lambda item: (item["route"]["price_inr"], item["route"]["route_id"])))
    best, best_score, visited = [], (0, 0, 0), 0

    def visit(index, chosen, cost, value):
        nonlocal best, best_score, visited
        visited += 1
        if visited > 250000:
            raise PactError("PLANNING_LIMIT", "Candidate search exceeded this demonstration's bound.")
        if index == len(orders):
            score = (value, len(chosen), -cost)
            if score > best_score:
                best, best_score = list(chosen), score
            return
        visit(index + 1, chosen, cost, value)
        for option in options[index]:
            order, route = option["order"], option["route"]
            key = (route["warehouse_id"], order["sku"])
            price = route["price_inr"]
            if cost + price <= budget and available.get(key, 0) >= order["quantity"]:
                available[key] -= order["quantity"]
                chosen.append(option)
                visit(index + 1, chosen, cost + price, value + order["value_inr"])
                chosen.pop()
                available[key] += order["quantity"]

    visit(0, [], 0, 0)
    return {"selected": best, "cost": -best_score[2], "value": best_score[0], "count": best_score[1],
            "atRisk": orders, "budget": budget, "blockedRoutes": sorted(blocked_routes), "searchStates": visited}


def facts_hash(snapshot):
    return digest({key: snapshot.get(key, []) for key in ("orders", "shipments", "inventory", "routes", "alerts")})


def rows(snapshot, solution=None):
    risks = {order["order_id"]: order for order in at_risk(snapshot)}
    selected = {item["order"]["order_id"]: item for item in (solution or {}).get("selected", [])}
    result = []
    for order in snapshot["orders"]:
        item = selected.get(order["order_id"])
        reason = ("Paid order; shipment arrives after the customer promise." if order["order_id"] in risks else
                  "Recovery already booked." if order.get("recovery") else
                  "Excluded: payment is not complete." if order["payment_status"] != "paid" else "Current shipment meets the promise.")
        result.append({"id": order["order_id"], "customer": order["customer_name"], "city": order["city"],
                       "total": order["value_inr"], "status": order["status"], "promiseAt": order["promised_at"],
                       "risk": order["order_id"] in risks, "reason": reason, "version": order["version"],
                       "recovery": {"action": f"Reserve {item['route']['carrier_name']} from {item['route']['warehouse_id']}" if item else "No selected recovery",
                                    "cost": item["route"]["price_inr"] if item else 0, "eligible": bool(item)}})
    return result
