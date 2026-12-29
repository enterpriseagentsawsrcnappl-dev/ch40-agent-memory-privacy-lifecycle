"""MCP server exposing the memory tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
Each tool takes `role`, and `customer_id` where it applies; the host sets both after its own check,
and `authorize` still applies.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools as memory_tools
from app.agent import MemoryAgent
from app.config import Settings, get_settings
from app.llm import build_extractor
from app.seed import seed
from app.store import Store, build_store

mcp = FastMCP("agent-memory-privacy")
_store: Store | None = None
_settings: Settings | None = None


def bind(store: Store, settings: Settings | None = None) -> None:
    global _store, _settings
    _store, _settings = store, settings or get_settings()


def _s() -> Store:
    global _store
    if _store is None:
        store = build_store(get_settings().database_url)
        seed(store)
        bind(store)
    assert _store is not None
    return _store


@mcp.tool(name="memory.write")
def memory_write(role: str, customer_id: str, message: str) -> dict[str, Any]:
    """Run one agent turn for a customer. Facts are stored only with consent. Requires write_memory."""
    memory_tools.authorize(role, "write_memory")
    store = _s()
    result = MemoryAgent(store, build_extractor(), _settings or get_settings()).turn(customer_id, message, datetime.now(timezone.utc))
    return {"reply": result.reply, "stored": result.stored, "skipped": result.skipped, "trace": result.trace}


@mcp.tool(name="memory.list")
def memory_list(role: str, customer_id: str) -> list[dict[str, Any]]:
    """A customer's stored items (each read is logged). Requires read_own for that customer."""
    memory_tools.authorize(role, "read_own")
    return memory_tools.list_memories(_s(), customer_id, f"mcp:{role}", datetime.now(timezone.utc))


@mcp.tool(name="memory.delete")
def memory_delete(role: str, customer_id: str) -> dict[str, Any]:
    """Delete all items for a customer. Requires delete_any (privacy officer)."""
    memory_tools.authorize(role, "delete_any")
    now = datetime.now(timezone.utc)
    return memory_tools.delete_customer(_s(), f"mcp:{role}", customer_id, now, now)


@mcp.tool(name="retention.run")
def retention_run(role: str) -> dict[str, Any]:
    """Run the retention job now. Requires retention."""
    memory_tools.authorize(role, "retention")
    return {"removed": memory_tools.expire_due(_s(), datetime.now(timezone.utc))}


if __name__ == "__main__":
    mcp.run()
