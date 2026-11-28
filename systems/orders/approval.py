"""Validate operator-issued capabilities; MCP processes cannot mint them."""
import base64
import hashlib
import hmac
import json
import os
import time

from fastapi import HTTPException


def reject(code: str, message: str, status: int = 409):
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


def check_approval(token: str, approval_id: str, order_id: str, route_id: str, *, allow_expired=False) -> dict:
    secret = os.environ.get("PACT_APPROVAL_SECRET", "")
    if not secret:
        reject("APPROVAL_UNAVAILABLE", "Operator approval signing is not configured.", 503)
    try:
        encoded, signature = token.split(".")
        expected = base64.urlsafe_b64encode(hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).digest()).decode().rstrip("=")
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature")
        claims = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if claims.get("v") != 1 or claims.get("approval_id") != approval_id:
            raise ValueError("approval")
        if not isinstance(claims.get("expires_at"), (int, float)):
            raise ValueError("expiry")
        if not allow_expired and claims["expires_at"] < time.time():
            reject("APPROVAL_EXPIRED", "Approval expired; inspect current state and approve a new plan.", 403)
        budget = claims["budget_inr"]
        total = claims["total_cost_inr"]
        if not isinstance(budget, int) or not isinstance(total, int) or not 0 <= total <= budget:
            raise ValueError("budget")
        lines = claims["orders"]
        if not isinstance(lines, list) or len({line["order_id"] for line in lines}) != len(lines):
            raise ValueError("duplicate orders")
        if sum(line["price_inr"] for line in lines) != total or not claims.get("plan_hash"):
            raise ValueError("total")
        matches = [line for line in lines if line["order_id"] == order_id and line["route_id"] == route_id]
        if len(matches) != 1:
            raise ValueError("scope")
        return matches[0]
    except HTTPException:
        raise
    except (ValueError, TypeError, KeyError, AttributeError):
        reject("INVALID_APPROVAL", "A valid operator approval for this exact recovery is required.", 403)
