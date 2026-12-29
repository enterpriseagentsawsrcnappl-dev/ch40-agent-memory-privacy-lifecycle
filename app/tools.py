"""Memory service tools. The agent, the REST API and the MCP server all call these functions.

Rules enforced here (not in the model):
- no memory is written without a recorded, granted consent for the item's scope;
- every item carries an expiry date and the tenant's KMS key alias;
- deletion removes every item of a customer and writes an audit record for each action;
- reads and deletes are logged; audit records hold a hash of the customer id, never the id itself.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app.store import Store

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\d[\d -]{8,}\d")
ROLE_ACTIONS = {
    "customer": {"read_own", "consent", "delete_own"},
    "agent": {"write_memory"},
    "privacy-officer": {"read_any", "delete_any", "retention", "audit"},
}


def authorize(role: str | None, action: str) -> None:
    """Deny by default: unknown roles and actions not granted to the role raise PermissionError."""
    if not role or action not in ROLE_ACTIONS.get(role, set()):
        raise PermissionError(f"role {role!r} may not {action}")


def mask(text: str) -> str:
    """E-mail addresses and phone numbers are masked before storage and before any reply."""
    return PHONE_RE.sub("[masked-phone]", EMAIL_RE.sub("[masked-email]", text))


def customer_ref(customer_id: str) -> str:
    return hashlib.sha256(customer_id.encode()).hexdigest()[:16]


def audit(store: Store, actor: str, action: str, customer_id: str, at: datetime, detail: str = "") -> dict[str, Any]:
    return store.put("audit", {"actor": actor, "action": action, "customer_ref": customer_ref(customer_id),
                               "at": at.isoformat(), "detail": detail})


def record_consent(store: Store, customer_id: str, scope: str, granted: bool, at: datetime) -> dict[str, Any]:
    return store.put("consent", {"id": f"{customer_id}|{scope}|{at.timestamp()}", "customer_id": customer_id,
                                 "scope": scope, "granted": granted, "at": at.isoformat()})


def has_consent(store: Store, customer_id: str, scope: str) -> bool:
    """The latest consent decision for the scope decides; no record means no consent."""
    records = [c for c in store.list("consent") if c["customer_id"] == customer_id and c["scope"] == scope]
    if not records:
        return False
    return max(records, key=lambda c: c["at"])["granted"] is True


def tenant_key(store: Store, customer_id: str) -> str:
    customer = store.get("customer", customer_id)
    if customer is None:
        raise KeyError(customer_id)
    tenant = store.get("tenant", customer["tenant_id"])
    return tenant["kms_key_alias"]


def write_memory(store: Store, customer_id: str, scope: str, text: str, now: datetime, retention_days: int) -> dict[str, Any]:
    """Store one memory item. Refuses without a granted consent for the scope."""
    if not has_consent(store, customer_id, scope):
        raise PermissionError("no consent recorded for this scope")
    item = store.put("memory", {
        "customer_id": customer_id, "scope": scope, "text": mask(text)[:500], "consent": True,
        "created_at": now.isoformat(), "expires_at": (now + timedelta(days=retention_days)).isoformat(),
        "kms_key_alias": tenant_key(store, customer_id),
    })
    return item


def list_memories(store: Store, customer_id: str, actor: str, now: datetime) -> list[dict[str, Any]]:
    items = [m for m in store.list("memory") if m["customer_id"] == customer_id]
    audit(store, actor, "read", customer_id, now, f"{len(items)} items")
    return items


def expire_due(store: Store, now: datetime, actor: str = "retention-job") -> int:
    """Delete items whose expiry has passed. Run on a schedule (EventBridge + Lambda in AWS)."""
    removed = 0
    for item in store.list("memory"):
        if datetime.fromisoformat(item["expires_at"]) <= now:
            store.delete("memory", item["id"])
            removed += 1
    audit(store, actor, "expire", "system", now, f"{removed} items")
    return removed


def delete_customer(store: Store, actor: str, customer_id: str, requested_at: datetime, now: datetime) -> dict[str, Any]:
    """Delete all of a customer's items. Returns how many were removed and whether it finished within the window."""
    doomed = [m for m in store.list("memory") if m["customer_id"] == customer_id]
    for item in doomed:
        store.delete("memory", item["id"])
    audit(store, actor, "delete", customer_id, now, f"{len(doomed)} items")
    return {"removed": len(doomed), "requested_at": requested_at.isoformat(), "completed_at": now.isoformat(),
            "within_window": now - requested_at <= timedelta(hours=24)}


def extract_facts(message: str) -> list[tuple[str, str]]:
    """Rule-based candidate facts: (scope, text). The consent check happens in the agent, not here."""
    facts = []
    for sentence in re.split(r"[.!?]\s*", message):
        match = re.search(r"\bI prefer (.+)", sentence, re.IGNORECASE)
        if match:
            facts.append(("preferences", f"Prefers {match.group(1).strip()}"))
    return facts
