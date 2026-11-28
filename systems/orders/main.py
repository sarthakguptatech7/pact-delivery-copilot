"""Independent fictional order-management application used by PACT."""
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel, Field

from approval import check_approval, reject

AS_OF = "2026-11-28T18:00:00+05:30"
DB_PATH = Path(os.environ.get("PACT_ORDERS_DB", str(Path(__file__).parent / "data" / "orders.sqlite")))
app = FastAPI(title="PACT Orders — fictional sample system", version="1.0.0")


def fixtures():
    rows = [
        ("O-1001", "Anika Rao", "Bengaluru", "SKU-HEADPHONES", 2499, "paid"),
        ("O-1002", "Kabir Shah", "Mumbai", "SKU-SPEAKER", 3999, "paid"),
        ("O-1003", "Meera Sethi", "Delhi", "SKU-KEYBOARD", 1799, "paid"),
        ("O-1004", "Rohan Joshi", "Pune", "SKU-HEADPHONES", 2499, "paid"),
        ("O-1005", "Isha Reddy", "Hyderabad", "SKU-WATCH", 4999, "paid"),
        ("O-1006", "Arjun Iyer", "Chennai", "SKU-SPEAKER", 3999, "paid"),
        ("O-1007", "Tara Malik", "Delhi", "SKU-KEYBOARD", 1799, "pending"),
        ("O-1008", "Dev Menon", "Bengaluru", "SKU-WATCH", 4999, "paid"),
    ]
    return [dict(order_id=oid, customer_name=name, city=city, sku=sku, quantity=1, value_inr=value,
                 payment_status=paid, promised_at="2026-11-29T20:00:00+05:30", status="processing",
                 version=1, recovery=None) for oid, name, city, sku, value, paid in rows]


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS orders (order_id TEXT PRIMARY KEY, document TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS idempotency (key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL)")
    return db


def seed(db):
    db.execute("DELETE FROM orders")
    db.execute("DELETE FROM idempotency")
    db.executemany("INSERT INTO orders VALUES (?, ?)", [(r["order_id"], json.dumps(r)) for r in fixtures()])


with connect() as _db:
    _db.execute("BEGIN IMMEDIATE")
    if not _db.execute("SELECT 1 FROM orders LIMIT 1").fetchone():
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


def find_order(db, order_id):
    row = db.execute("SELECT document FROM orders WHERE order_id=?", (order_id,)).fetchone()
    if not row:
        reject("ORDER_NOT_FOUND", "Order does not exist.", 404)
    return json.loads(row[0])


@app.get("/orders")
def list_orders() -> dict:
    """List fictional orders including payment, promised delivery, value and current versions."""
    with connect() as db:
        return {"as_of": AS_OF, "currency": "INR", "orders": [json.loads(r[0]) for r in db.execute("SELECT document FROM orders ORDER BY order_id")]}


@app.get("/orders/{order_id}")
def get_order(order_id: str) -> dict:
    """Read one order and its current version before applying an approved repair."""
    with connect() as db:
        return {"order": find_order(db, order_id)}


class RepairRequest(BaseModel):
    expected_version: int = Field(ge=1)
    reservation_id: str = Field(min_length=1, max_length=120)
    route_id: str = Field(min_length=1, max_length=120)
    approval_id: str = Field(min_length=1, max_length=120)
    approval_token: str = Field(min_length=1, max_length=16000)
    idempotency_key: str = Field(min_length=1, max_length=200)


@app.post("/orders/{order_id}/repair")
def repair_order(order_id: str, request: RepairRequest) -> dict:
    """Book a version-checked order recovery after an operator has approved the exact signed plan."""
    capability = check_approval(request.approval_token, request.approval_id, order_id, request.route_id)
    if capability.get("expected_order_version") != request.expected_version:
        reject("APPROVAL_SCOPE", "Order version differs from approved plan.", 403)
    raw = request.model_dump()
    fingerprint = hashlib.sha256(json.dumps({"order_id": order_id, "request": raw}, sort_keys=True).encode()).hexdigest()
    with transaction() as db:
        prior = db.execute("SELECT fingerprint,response FROM idempotency WHERE key=?", (request.idempotency_key,)).fetchone()
        if prior:
            if prior[0] != fingerprint:
                reject("IDEMPOTENCY_CONFLICT", "This key was already used for a different request.")
            return {**json.loads(prior[1]), "replayed": True}
        order = find_order(db, order_id)
        if order["version"] != request.expected_version:
            reject("STALE_ORDER", "Order changed since this plan was approved.")
        if order["payment_status"] != "paid" or order["recovery"] is not None:
            reject("ORDER_NOT_REPAIRABLE", "Order must be paid and must not already have a recovery.")
        order.update(status="recovery_booked", version=order["version"] + 1,
                     recovery={"reservation_id": request.reservation_id, "route_id": request.route_id, "approval_id": request.approval_id})
        db.execute("UPDATE orders SET document=? WHERE order_id=?", (json.dumps(order), order_id))
        response = {"order": order}
        db.execute("INSERT INTO idempotency VALUES(?,?,?)", (request.idempotency_key, fingerprint, json.dumps(response)))
        return response


class ResetRequest(BaseModel):
    confirmation: str


@app.post("/demo/reset")
def reset_demo(request: ResetRequest) -> dict:
    if request.confirmation != "RESET_FICTIONAL_FIXTURES":
        reject("RESET_CONFIRMATION", "Explicit fictional fixture reset confirmation required.", 400)
    with transaction() as db:
        seed(db)
    return {"ok": True, "fictional": True, "orders": 8}


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "orders", "fictional": True, "as_of": AS_OF}
