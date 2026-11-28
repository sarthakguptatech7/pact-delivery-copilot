"""Independent fictional fulfillment application; its SQLite store is separate from orders."""
import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel, Field

from approval import check_approval, reject

AS_OF = "2026-11-28T18:00:00+05:30"
ALERTS_ENABLED = True
DB_PATH = Path(os.environ.get("PACT_FULFILLMENT_DB", str(Path(__file__).parent / "data" / "fulfillment.sqlite")))
app = FastAPI(title="PACT Fulfillment — fictional sample system", version="1.0.0")


def route_fixtures():
    rows = [
        ("R-01", "swift", "Swift", "BLR-HUB", "BLR", "Bengaluru", 180, "18:00", "20:00"),
        ("R-02", "jetline", "Jetline", "MUM-HUB", "MUM", "Mumbai", 220, "17:00", "20:00"),
        ("R-03", "swift", "Swift", "DEL-HUB", "DEL", "Delhi", 160, "18:00", "20:00"),
        ("R-04", "jetline", "Jetline", "MUM-HUB", "MUM", "Pune", 140, "16:00", "20:00"),
        ("R-05", "swift", "Swift", "BLR-HUB", "BLR", "Hyderabad", 300, "19:00", "21:00"),
        ("R-06", "steady", "Steady", "MUM-HUB-2", "MUM", "Pune", 260, "19:00", "21:00"),
        ("R-07", "steady", "Steady", "MUM-HUB-2", "MUM", "Mumbai", 320, "19:00", "21:00"),
        ("R-08", "budget", "Budget", "BLR-HUB-2", "BLR", "Hyderabad", 120, "19:00", "17:00"),
        ("R-09", "swift", "Swift", "BLR-HUB", "BLR", "Chennai", 180, "18:00", "20:00"),
    ]
    return [dict(route_id=rid, carrier_id=cid, carrier_name=name, hub_id=hub, warehouse_id=warehouse,
                 destination=city, price_inr=price, estimated_delivery=f"2026-11-29T{eta}:00+05:30",
                 cutoff_at=f"2026-11-28T{cutoff}:00+05:30", active=True, version=1)
            for rid, cid, name, hub, warehouse, city, price, eta, cutoff in rows]


def inventory_fixtures():
    return [dict(warehouse_id=w, sku=s, available=n, version=1) for w, s, n in [
        ("BLR", "SKU-HEADPHONES", 1), ("MUM", "SKU-HEADPHONES", 1),
        ("MUM", "SKU-SPEAKER", 1), ("BLR", "SKU-SPEAKER", 1),
        ("DEL", "SKU-KEYBOARD", 1), ("BLR", "SKU-WATCH", 1),
    ]]


def shipment_fixtures():
    return [dict(shipment_id=f"S-{i}", order_id=f"O-{i}", carrier_id="legacy-line",
                 estimated_delivery=("2026-11-29T17:00:00+05:30" if i in (1006, 1008) else "2026-11-30T21:00:00+05:30"),
                 status="in_transit", version=1) for i in range(1001, 1009)]


def current_alerts():
    if not ALERTS_ENABLED:
        return []
    return [{"alert_id": "ALERT-MUM-01", "carrier_id": "jetline", "hub_id": "MUM-HUB",
             "affected_route_ids": ["R-02", "R-04"], "severity": "blocked",
             "reason": "Fictional Jetline Mumbai hub outage; departures paused until 30 November.",
             "active": True, "version": 1}]


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS inventory (warehouse_id TEXT, sku TEXT, available INTEGER NOT NULL CHECK(available>=0), version INTEGER NOT NULL, PRIMARY KEY(warehouse_id,sku))")
    db.execute("CREATE TABLE IF NOT EXISTS reservations (reservation_id TEXT PRIMARY KEY, approval_id TEXT NOT NULL, order_id TEXT NOT NULL, document TEXT NOT NULL, UNIQUE(approval_id,order_id))")
    db.execute("CREATE TABLE IF NOT EXISTS idempotency (key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL)")
    return db


def seed(db):
    for table in ("inventory", "reservations", "idempotency"):
        db.execute(f"DELETE FROM {table}")
    db.executemany("INSERT INTO inventory VALUES(?,?,?,?)", [(i["warehouse_id"], i["sku"], i["available"], i["version"]) for i in inventory_fixtures()])


with connect() as _db:
    _db.execute("BEGIN IMMEDIATE")
    if not _db.execute("SELECT 1 FROM inventory LIMIT 1").fetchone():
        seed(_db)
    _db.commit()


@contextmanager
def transaction():
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def get_inventory_row(db, warehouse_id, sku):
    row = db.execute("SELECT * FROM inventory WHERE warehouse_id=? AND sku=?", (warehouse_id, sku)).fetchone()
    if not row:
        reject("NO_STOCK", "This warehouse does not stock the requested SKU.")
    return dict(row)


def get_reservation(db, reservation_id):
    row = db.execute("SELECT document FROM reservations WHERE reservation_id=?", (reservation_id,)).fetchone()
    if not row:
        reject("RESERVATION_NOT_FOUND", "Reservation does not exist.", 404)
    return json.loads(row[0])


def fingerprint(operation, request):
    return hashlib.sha256(json.dumps({"operation": operation, "request": request.model_dump()}, sort_keys=True).encode()).hexdigest()


def replay(db, key, digest):
    prior = db.execute("SELECT fingerprint,response FROM idempotency WHERE key=?", (key,)).fetchone()
    if prior:
        if prior[0] != digest:
            reject("IDEMPOTENCY_CONFLICT", "This key was already used for a different request.")
        return {**json.loads(prior[1]), "replayed": True}


def save_response(db, key, digest, response):
    db.execute("INSERT INTO idempotency VALUES(?,?,?)", (key, digest, json.dumps(response)))
    return response


@app.get("/shipments")
def list_shipments() -> dict:
    """List current shipment estimates for joining against order promises and payment state."""
    return {"as_of": AS_OF, "shipments": shipment_fixtures()}


@app.get("/inventory")
def list_inventory() -> dict:
    """Read available stock and optimistic versions in each fulfillment warehouse."""
    with connect() as db:
        return {"as_of": AS_OF, "inventory": [dict(r) for r in db.execute("SELECT * FROM inventory ORDER BY warehouse_id,sku")]}


@app.get("/routes")
def list_routes() -> dict:
    """Read carrier routes, INR costs, delivery estimates, hub IDs and dispatch cutoffs."""
    return {"as_of": AS_OF, "routes": route_fixtures()}


@app.get("/reservations")
def list_reservations() -> dict:
    """Inspect recovery reservation states after success, compensation or uncertain execution."""
    with connect() as db:
        return {"reservations": [json.loads(r[0]) for r in db.execute("SELECT document FROM reservations ORDER BY reservation_id")]}


class ReserveRequest(BaseModel):
    order_id: str
    route_id: str
    sku: str
    quantity: int = Field(ge=1, le=20)
    expected_inventory_version: int = Field(ge=1)
    expected_route_version: int = Field(ge=1)
    approval_id: str = Field(min_length=1, max_length=120)
    approval_token: str = Field(min_length=1, max_length=16000)
    idempotency_key: str = Field(min_length=1, max_length=200)


@app.post("/reservations")
def reserve_stock(request: ReserveRequest) -> dict:
    """Reserve exact approved stock on a valid route with version checks and idempotency."""
    capability = check_approval(request.approval_token, request.approval_id, request.order_id, request.route_id)
    for field in ("sku", "quantity", "expected_inventory_version", "expected_route_version"):
        if capability.get(field) != getattr(request, field):
            reject("APPROVAL_SCOPE", f"{field} differs from approved plan.", 403)
    routes = [r for r in route_fixtures() if r["route_id"] == request.route_id]
    if not routes:
        reject("ROUTE_NOT_FOUND", "Route does not exist.", 404)
    route = routes[0]
    if capability.get("price_inr") != route["price_inr"]:
        reject("PRICE_CHANGED", "Route price differs from approved plan.")
    digest = fingerprint("reserve", request)
    with transaction() as db:
        previous = replay(db, request.idempotency_key, digest)
        if previous:
            return previous
        if not route["active"] or datetime.fromisoformat(route["cutoff_at"]) <= datetime.fromisoformat(AS_OF):
            reject("ROUTE_CLOSED", "Route is inactive or its dispatch cutoff has passed.")
        if any(a["active"] and request.route_id in a["affected_route_ids"] for a in current_alerts()):
            reject("CARRIER_ALERT", "An active carrier alert blocks this route. Rediscover and replan.")
        if route["version"] != request.expected_route_version:
            reject("STALE_ROUTE", "Route changed since approval.")
        for row in db.execute("SELECT document FROM reservations WHERE order_id=?", (request.order_id,)):
            prior = json.loads(row[0])
            if prior["approval_id"] == request.approval_id or prior["status"] in ("reserved", "committed"):
                reject("ALREADY_RESERVED", "This order or approval already has a reservation; inspect it before retrying.")
        stock = get_inventory_row(db, route["warehouse_id"], request.sku)
        if stock["version"] != request.expected_inventory_version:
            reject("STALE_INVENTORY", "Inventory changed since approval.")
        if stock["available"] < request.quantity:
            reject("INSUFFICIENT_STOCK", "Not enough stock remains for this recovery.")
        db.execute("UPDATE inventory SET available=available-?,version=version+1 WHERE warehouse_id=? AND sku=?", (request.quantity, route["warehouse_id"], request.sku))
        reservation = dict(reservation_id="RES-" + uuid.uuid4().hex[:12], order_id=request.order_id,
                           route_id=request.route_id, warehouse_id=route["warehouse_id"], sku=request.sku,
                           quantity=request.quantity, cost_inr=route["price_inr"], status="reserved", version=1,
                           approval_id=request.approval_id)
        db.execute("INSERT INTO reservations VALUES(?,?,?,?)", (reservation["reservation_id"], request.approval_id, request.order_id, json.dumps(reservation)))
        return save_response(db, request.idempotency_key, digest, {"reservation": reservation, "inventory": get_inventory_row(db, route["warehouse_id"], request.sku)})


class TransitionRequest(BaseModel):
    expected_version: int = Field(ge=1)
    approval_id: str = Field(min_length=1, max_length=120)
    approval_token: str = Field(min_length=1, max_length=16000)
    idempotency_key: str = Field(min_length=1, max_length=200)


def transition(reservation_id, request, action):
    digest = fingerprint(f"{action}:{reservation_id}", request)
    with transaction() as db:
        reservation = get_reservation(db, reservation_id)
        check_approval(request.approval_token, request.approval_id, reservation["order_id"], reservation["route_id"], allow_expired=action == "release")
        if reservation["approval_id"] != request.approval_id:
            reject("APPROVAL_SCOPE", "Reservation belongs to a different approval.", 403)
        previous = replay(db, request.idempotency_key, digest)
        if previous:
            return previous
        if reservation["version"] != request.expected_version or reservation["status"] != "reserved":
            reject("RESERVATION_STATE", "Reservation is not at the approved active version.")
        reservation["status"] = "committed" if action == "commit" else "released"
        reservation["version"] += 1
        db.execute("UPDATE reservations SET document=? WHERE reservation_id=?", (json.dumps(reservation), reservation_id))
        response = {"reservation": reservation}
        if action == "release":
            db.execute("UPDATE inventory SET available=available+?,version=version+1 WHERE warehouse_id=? AND sku=?", (reservation["quantity"], reservation["warehouse_id"], reservation["sku"]))
            response["inventory"] = get_inventory_row(db, reservation["warehouse_id"], reservation["sku"])
        return save_response(db, request.idempotency_key, digest, response)


@app.post("/reservations/{reservation_id}/commit")
def commit_reservation(reservation_id: str, request: TransitionRequest) -> dict:
    """Finalize this exact approved reservation after the order repair succeeds."""
    return transition(reservation_id, request, "commit")


@app.post("/reservations/{reservation_id}/release")
def release_reservation(reservation_id: str, request: TransitionRequest) -> dict:
    """Compensate a failed order repair by releasing its still-reserved stock; committed stock is protected."""
    return transition(reservation_id, request, "release")


class ResetRequest(BaseModel):
    confirmation: str


@app.post("/demo/reset")
def reset_demo(request: ResetRequest) -> dict:
    if request.confirmation != "RESET_FICTIONAL_FIXTURES":
        reject("RESET_CONFIRMATION", "Explicit fictional fixture reset confirmation required.", 400)
    with transaction() as db:
        seed(db)
    return {"ok": True, "fictional": True, "alerts_enabled": ALERTS_ENABLED}


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "fulfillment", "fictional": True, "as_of": AS_OF, "alerts_enabled": ALERTS_ENABLED}


# PACT_LIVE_DISCOVERY_ENDPOINT
@app.get("/carrier-alerts")
def get_carrier_alerts() -> dict:
    """Read active carrier hub outages before selecting or approving a recovery route."""
    return {"as_of": AS_OF, "alerts": current_alerts()}
