"""Demo data: synthetic customers and their tenant keys. No real customer data."""

from __future__ import annotations

from app.store import Store

TENANTS = [{"id": "tenant-retail", "kms_key_alias": "alias/memory-tenant-retail"},
           {"id": "tenant-premier", "kms_key_alias": "alias/memory-tenant-premier"}]
CUSTOMERS = [
    {"id": "CUST-A1", "tenant_id": "tenant-retail", "name": "Synthetic Customer A1"},
    {"id": "CUST-B2", "tenant_id": "tenant-premier", "name": "Synthetic Customer B2"},
]


def seed(store: Store) -> None:
    if store.list("tenant"):
        return
    for tenant in TENANTS:
        store.put("tenant", tenant)
    for customer in CUSTOMERS:
        store.put("customer", customer)
