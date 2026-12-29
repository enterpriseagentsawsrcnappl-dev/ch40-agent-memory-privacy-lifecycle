# Request Flow: Agent Turn and Customer Delete

This sequence follows two requests through the service: an agent turn at `POST /v1/conversations/turns`, which stores only facts that have granted consent, and a customer delete at `DELETE /v1/customers/{customer_id}/memories`, which removes the customer's items and writes an audit record. Both routes check the `X-Role` header first, and the delete route also checks that a customer deletes only their own items. Every stored item carries an expiry date and the tenant's KMS key alias.

```mermaid
sequenceDiagram
    participant Client as HTTP client
    participant API as app/main.py
    participant Agent as MemoryAgent
    participant Tools as app/tools.py
    participant Store as Store
    Client->>API: POST /v1/conversations/turns (X-Role agent, X-Customer-Id)
    API->>Tools: authorize(role, write_memory)
    API->>Agent: turn(customer, message, now)
    Agent->>Agent: extract candidate facts (rules)
    loop each candidate fact
        Agent->>Tools: has_consent(customer, scope)
        Tools->>Store: list consent records
        Store-->>Tools: latest decision
        alt consent granted
            Agent->>Tools: write_memory (mask, expiry, KMS alias)
            Tools->>Store: put memory record
        else no consent
            Agent->>Agent: record no_consent in trace
        end
    end
    Agent-->>API: TurnResult (reply, stored, skipped, trace)
    API-->>Client: 200 TurnOut
    Client->>API: DELETE /v1/customers/CUST-A1/memories
    API->>API: privacy-officer, or customer whose X-Customer-Id matches
    API->>Tools: delete_customer(actor, customer, requested_at, now)
    Tools->>Store: delete each memory record of the customer
    Tools->>Store: put audit record (customer as SHA-256 prefix)
    Tools-->>API: removed count, within_window
    API-->>Client: 200 DeleteOut
```
