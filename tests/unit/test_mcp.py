import asyncio

import pytest

from app import mcp_server
from app.config import Settings


@pytest.fixture(autouse=True)
def bound(store):
    mcp_server.bind(store, Settings())


def test_mcp_server_exposes_the_four_memory_tools():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"memory.write", "memory.list", "memory.delete", "retention.run"}


def test_mcp_memory_write_without_consent_is_safe():
    result = asyncio.run(mcp_server.mcp.call_tool("memory.write", {"role": "agent", "customer_id": "CUST-A1", "message": "I prefer email."}))
    assert "stored" in str(result) and "no_consent" in str(result)


def test_mcp_customer_cannot_delete_memories():
    with pytest.raises(Exception, match="may not delete_any"):
        asyncio.run(mcp_server.mcp.call_tool("memory.delete", {"role": "customer", "customer_id": "CUST-A1"}))
