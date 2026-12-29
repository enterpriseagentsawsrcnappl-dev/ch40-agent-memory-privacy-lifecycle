# Architecture: Agent Memory Privacy and Lifecycle Service

This diagram shows how the FastAPI routes in `app/main.py`, the MCP server in `app/mcp_server.py` and the retention job share the consent, write, delete and audit rules in `app/tools.py`. The model is not in the write path: `app/llm.py` only proposes facts through rules, and the agent asks the tools for consent before any write. The DynamoDB adapter in `app/aws.py` is an AWS stand-in that no test or compose check calls, so the offline store holds the data.

```mermaid
flowchart LR
    Client["HTTP client (X-Role, X-Customer-Id)"] --> API["app/main.py FastAPI routes"]
    MCPHost["MCP host (stdio)"] --> MCP["app/mcp_server.py FastMCP tools"]
    API --> Agent["app/agent.py MemoryAgent"]
    MCP --> Agent
    Agent --> LLM["app/llm.py OfflineFactExtractor"]
    Agent --> Tools["app/tools.py authorize, has_consent, write_memory, mask"]
    API --> Tools
    MCP --> Tools
    Tools --> Store["app/store.py Store (MemoryStore or PostgresStore)"]
    Seed["app/seed.py synthetic customers and tenants"] --> Store
    Tools -. "AWS stand-in, not called" .-> AWS["app/aws.py DynamoDB with TTL"]
```
