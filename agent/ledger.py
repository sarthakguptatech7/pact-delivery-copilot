"""Durable approval and execution ledger, separate from both business databases."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sqlite3
import time
import uuid
from pathlib import Path

from .mcp_bridge import PactError, canonical


def token(payload, secret):
    if not secret or len(secret) < 32:
        raise PactError("SIGNING_UNAVAILABLE", "The shared approval secret must contain at least 32 characters.", 503)
    encode = lambda value: base64.urlsafe_b64encode(value).decode().rstrip("=")
    body = encode(canonical(payload).encode())
    return body + "." + encode(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())


class Ledger:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.db() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY, hash TEXT NOT NULL, body TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS approvals(id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, hash TEXT NOT NULL,
                token TEXT NOT NULL, expires INTEGER NOT NULL, consumed INTEGER NOT NULL DEFAULT 0);
              CREATE TABLE IF NOT EXISTS executions(approval_id TEXT PRIMARY KEY, body TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL, action TEXT NOT NULL, body TEXT NOT NULL);
            """)

    def db(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def audit(self, action, details):
        with self.db() as db:
            db.execute("INSERT INTO audit(created,action,body) VALUES(?,?,?)", (time.time(), action, canonical(details)))

    def events(self):
        with self.db() as db:
            return [{"id": row["id"], "timestamp": row["created"], "action": row["action"], **json.loads(row["body"])}
                    for row in db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 200")]

    def save_plan(self, plan):
        with self.db() as db:
            db.execute("INSERT INTO plans VALUES(?,?,?)", (plan["id"], plan["hash"], canonical(plan)))

    def plan(self, plan_id):
        with self.db() as db:
            row = db.execute("SELECT body FROM plans WHERE id=?", (plan_id,)).fetchone()
        if not row:
            raise PactError("PLAN_NOT_FOUND", "Prepare a fresh recovery plan first.", 404)
        return json.loads(row["body"])

    def approve(self, plan, supplied_hash, confirmed, secret):
        if confirmed is not True or not hmac.compare_digest(plan["hash"], supplied_hash):
            raise PactError("APPROVAL_MISMATCH", "Confirm the exact displayed plan hash.", 409)
        if not plan["eligible"]:
            raise PactError("PLAN_INELIGIBLE", "This plan contains no eligible recoveries.", 409)
        approval_id = "apr_" + uuid.uuid4().hex[:20]
        expires = int(time.time()) + 900
        payload = {"v": 1, "approval_id": approval_id, "expires_at": expires, "plan_hash": plan["hash"],
                   "budget_inr": plan["budget"], "total_cost_inr": plan["cost"], "orders": plan["approvalLines"]}
        proof = token(payload, secret)
        with self.db() as db:
            db.execute("INSERT INTO approvals(id,plan_id,hash,token,expires) VALUES(?,?,?,?,?)",
                       (approval_id, plan["id"], plan["hash"], proof, expires))
        return {"id": approval_id, "planId": plan["id"], "planHash": plan["hash"], "expiresAt": expires}

    def begin(self, plan_id, approval_id):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            if not row or row["plan_id"] != plan_id:
                raise PactError("APPROVAL_REQUIRED", "A matching reviewed approval is required.", 409)
            execution = db.execute("SELECT body FROM executions WHERE approval_id=?", (approval_id,)).fetchone()
            if execution:
                previous = json.loads(execution["body"])
                if previous["status"] == "running":
                    raise PactError("EXECUTION_PENDING", "The prior attempt is unresolved; inspect its state before retrying.", 409)
                return dict(row), {**previous, "replayed": True}
            if row["consumed"] or row["expires"] < time.time():
                raise PactError("APPROVAL_EXPIRED", "The approval is expired or has already been consumed.", 409)
            db.execute("UPDATE approvals SET consumed=1 WHERE id=?", (approval_id,))
            db.execute("INSERT INTO executions VALUES(?,?)", (approval_id, canonical({"status": "running", "planId": plan_id})))
            return dict(row), None

    def finish(self, approval_id, execution):
        with self.db() as db:
            db.execute("UPDATE executions SET body=? WHERE approval_id=?", (canonical(execution), approval_id))

    def last_execution(self):
        with self.db() as db:
            row = db.execute("SELECT body FROM executions ORDER BY rowid DESC LIMIT 1").fetchone()
        return json.loads(row["body"]) if row else None

    def reset(self):
        with self.db() as db:
            db.executescript("DELETE FROM executions;DELETE FROM approvals;DELETE FROM plans;")
