# MCP and Agent Invocations

This sequence shows how an MCP host calls the four tools in `app/mcp_server.py`. Each tool checks its own permission with `authorize` in `app/tools.py` before it touches the store, so a role without the permission gets a tool error and no data. The `memory.write` tool runs the same `MemoryAgent` turn as the HTTP route, and the consent check still applies inside it.

```mermaid
sequenceDiagram
    participant Host as "MCP host"
    participant Srv as "app/mcp_server.py FastMCP"
    participant Tools as "app/tools.py"
    participant Agent as "MemoryAgent"
    participant Store as "Store"
    Host->>Srv: memory.write (role, customer_id, message)
    Srv->>Tools: authorize(role, write_memory)
    alt not allowed
        Srv-->>Host: tool error
    else allowed
        Srv->>Agent: turn(customer_id, message)
        Agent->>Tools: has_consent, then write_memory per granted fact
        Tools->>Store: consent and memory records
        Srv-->>Host: reply, stored, skipped, trace
    end
    Host->>Srv: memory.list (role, customer_id)
    Srv->>Tools: authorize(role, read_own), list_memories
    Tools->>Store: memory records and audit read entry
    Srv-->>Host: items
    Host->>Srv: memory.delete (role, customer_id)
    Srv->>Tools: authorize(role, delete_any), delete_customer
    Tools->>Store: delete memory records and audit delete entry
    Srv-->>Host: removed, within_window
    Host->>Srv: retention.run (role)
    Srv->>Tools: authorize(role, retention), expire_due
    Tools->>Store: delete expired items and audit expire entry
    Srv-->>Host: removed count
```
