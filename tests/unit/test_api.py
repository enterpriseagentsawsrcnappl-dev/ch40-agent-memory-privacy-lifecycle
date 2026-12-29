import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import MemoryAgent
from app.config import Settings
from app.llm import build_extractor
from app.seed import seed
from app.store import MemoryStore

ALICE = {"X-Role": "customer", "X-Customer-Id": "CUST-A1"}
BOB = {"X-Role": "customer", "X-Customer-Id": "CUST-B2"}
AGENT = {"X-Role": "agent", "X-Customer-Id": "CUST-A1"}
OFFICER = {"X-Role": "privacy-officer", "X-Customer-Id": "ops"}


@pytest.fixture
def client():
    store = MemoryStore()
    seed(store)
    main._state["store"] = store
    main._state["agent"] = MemoryAgent(store, build_extractor(), Settings())
    return TestClient(main.app)


def test_health(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_missing_customer_header_is_unauthenticated(client):
    r = client.get("/v1/memories", headers={"X-Role": "customer"})
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


def test_turn_without_consent_stores_nothing(client):
    r = client.post("/v1/conversations/turns", json={"message": "I prefer email."}, headers=AGENT)
    assert r.status_code == 200 and r.json()["stored"] == 0


def test_consent_then_turn_stores_and_customer_sees_item(client):
    assert client.post("/v1/consents", json={"scope": "preferences", "granted": True}, headers=ALICE).status_code == 201
    assert client.post("/v1/conversations/turns", json={"message": "I prefer email."}, headers=AGENT).json()["stored"] == 1
    items = client.get("/v1/memories", headers=ALICE).json()
    assert len(items) == 1 and items[0]["text"] == "Prefers email" and items[0]["kms_key_alias"]


def test_customer_cannot_delete_another_customer(client):
    r = client.delete("/v1/customers/CUST-A1/memories", headers=BOB)
    assert r.status_code == 403


def test_customer_deletes_own_items_and_gets_window_result(client):
    client.post("/v1/consents", json={"scope": "preferences", "granted": True}, headers=ALICE)
    client.post("/v1/conversations/turns", json={"message": "I prefer email."}, headers=AGENT)
    r = client.delete("/v1/customers/CUST-A1/memories", headers=ALICE)
    assert r.status_code == 200 and r.json()["removed"] == 1 and r.json()["within_window"] is True
    assert client.get("/v1/memories", headers=ALICE).json() == []


def test_agent_role_cannot_read_audit_and_officer_can(client):
    assert client.get("/v1/audit", headers=AGENT).status_code == 403
    assert client.get("/v1/audit", headers=OFFICER).status_code == 200


def test_retention_run_is_officer_only(client):
    assert client.post("/v1/retention/runs", headers=ALICE).status_code == 403
    assert client.post("/v1/retention/runs", headers=OFFICER).json() == {"removed": 0}


def test_openapi_documents_routes(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/consents", "/v1/conversations/turns", "/v1/memories", "/v1/retention/runs"):
        assert "summary" in next(iter(spec["paths"][path].values()))
