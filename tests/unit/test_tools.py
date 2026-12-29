from datetime import timedelta

import pytest

from app.tools import (authorize, customer_ref, delete_customer, expire_due, extract_facts, has_consent, list_memories,
                       mask, record_consent, tenant_key, write_memory)
from tests.unit.conftest import NOW


def test_no_item_is_stored_without_consent(store):
    with pytest.raises(PermissionError):
        write_memory(store, "CUST-A1", "preferences", "Prefers email", NOW, 30)
    assert store.list("memory") == []


def test_latest_consent_decision_wins(store):
    record_consent(store, "CUST-A1", "preferences", True, NOW)
    record_consent(store, "CUST-A1", "preferences", False, NOW + timedelta(minutes=5))
    assert has_consent(store, "CUST-A1", "preferences") is False


def test_consent_is_per_scope(store):
    record_consent(store, "CUST-A1", "preferences", True, NOW)
    assert has_consent(store, "CUST-A1", "profile") is False


def test_expired_items_are_gone_within_24_hours_of_expiry(store, consented):
    consented.turn("CUST-A1", "I prefer email contact.", NOW)
    expiry = NOW + timedelta(days=30)
    assert expire_due(store, expiry - timedelta(seconds=1)) == 0
    assert expire_due(store, expiry + timedelta(hours=23)) == 1
    assert store.list("memory") == []


def test_deletion_removes_all_items_for_the_customer(store, consented):
    consented.turn("CUST-A1", "I prefer email contact.", NOW)
    consented.turn("CUST-A1", "I prefer evening calls.", NOW)
    record_consent(store, "CUST-B2", "preferences", True, NOW)
    write_memory(store, "CUST-B2", "preferences", "Prefers post", NOW, 30)
    result = delete_customer(store, "privacy-officer", "CUST-A1", NOW, NOW + timedelta(hours=2))
    assert result["removed"] == 2 and result["within_window"] is True
    assert [m["customer_id"] for m in store.list("memory")] == ["CUST-B2"]


def test_deletion_outside_24_hours_is_reported(store):
    result = delete_customer(store, "privacy-officer", "CUST-A1", NOW, NOW + timedelta(hours=25))
    assert result["within_window"] is False


def test_every_read_and_delete_is_logged_with_hashed_customer(store, consented):
    consented.turn("CUST-A1", "I prefer email contact.", NOW)
    list_memories(store, "CUST-A1", "customer:customer", NOW)
    delete_customer(store, "privacy-officer", "CUST-A1", NOW, NOW)
    actions = [a["action"] for a in store.list("audit")]
    assert actions == ["read", "delete"]
    for entry in store.list("audit"):
        assert "CUST-A1" not in str(entry) and entry["customer_ref"] == customer_ref("CUST-A1")


def test_encryption_uses_the_tenant_key(store, consented):
    item = consented.turn("CUST-A1", "I prefer email contact.", NOW)
    stored = store.list("memory")[0]
    assert stored["kms_key_alias"] == tenant_key(store, "CUST-A1") == "alias/memory-tenant-retail"
    assert tenant_key(store, "CUST-B2") == "alias/memory-tenant-premier"
    assert item.stored == 1


def test_contact_details_are_masked_before_storage(store, consented):
    consented.turn("CUST-A1", "I prefer contact at jane.doe@example.test or +44 7700 900123.", NOW)
    text = store.list("memory")[0]["text"]
    assert "jane.doe" not in text and "900123" not in text


def test_mask_hides_email_and_phone():
    assert mask("mail a@b.test or 07700 900123") == "mail [masked-email] or [masked-phone]"


def test_extract_facts_finds_preferences_only():
    assert extract_facts("I prefer email. The weather is nice.") == [("preferences", "Prefers email")]
    assert extract_facts("Nothing to remember here") == []


def test_deny_by_default_for_roles_and_actions():
    with pytest.raises(PermissionError):
        authorize(None, "read_own")
    with pytest.raises(PermissionError):
        authorize("customer", "delete_any")
    with pytest.raises(PermissionError):
        authorize("agent", "audit")
