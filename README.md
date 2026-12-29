# Agent Memory Privacy and Lifecycle Service (ch40)

A memory service for a consumer-finance assistant. The agent may propose facts to remember, but a fact is
stored only when the customer has recorded consent for its scope. Every item carries a retention expiry and
its tenant's KMS key alias. The customer can see their items, a privacy officer can delete a customer's
items, a retention job expires items, and every read and delete is audited with a hashed customer reference.
All customers and data are synthetic.

## Architecture

```
X-Role + X-Customer-Id (set by the gateway)  ──>  authorize(role, action)   deny by default
agent turn (plain loop, no LangGraph):
    extract candidate facts (rules) -> has_consent(scope)? -> write_memory (mask, expiry, KMS alias) -> reply
retention job: expire_due(now) removes items past expires_at   (EventBridge + Lambda in AWS)
delete: delete_customer removes all items for the customer, audits, reports within_window
audit: every read, delete and expiry run; customer id stored only as a SHA-256 prefix
Store: MemoryStore (tests) / PostgresStore (compose)
AWS (not run here): DynamoDB memory table with TTL attribute expires_epoch (app/aws.py)
```

The model never writes memory: it is not in the write path at all. The consent check and the write
are enforced in `tools.py`, and the agent only calls them.

## Endpoints

Swagger UI: http://localhost:19040/docs (OpenAPI at `/openapi.json`). Routes except health need `X-Role`;
customer routes also need `X-Customer-Id`.

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live`, `/health/ready` | none | probes |
| POST | `/v1/consents` | customer | record consent for `preferences` or `profile` (201) |
| POST | `/v1/conversations/turns` | agent | one turn; stores only consented facts |
| GET | `/v1/memories` | customer | the customer's own items (read is logged) |
| DELETE | `/v1/customers/{customer_id}/memories` | customer (self) or privacy-officer | delete all items |
| POST | `/v1/retention/runs` | privacy-officer | run the retention job (201) |
| GET | `/v1/audit` | privacy-officer | audit log |

Errors use `{"code", "message"}`: 401 `unauthenticated`, 403 `forbidden`, 404 `not_found`.

## MCP tools

`python -m app.mcp_server` (stdio). Each tool takes `role`, and `customer_id` where it applies.

| Tool | Permission | Purpose |
|---|---|---|
| `memory.write` | write_memory | one agent turn for a customer |
| `memory.list` | read_own | a customer's items (logged) |
| `memory.delete` | delete_any | delete a customer's items |
| `retention.run` | retention | run the retention job |

## Architecture and flow diagrams

Short forms are below. Full versions are in `docs/`.

```mermaid
flowchart LR
    Client["HTTP client"] --> API["app/main.py routes"]
    Host["MCP host"] --> MCP["app/mcp_server.py tools"]
    API --> Agent["app/agent.py MemoryAgent"]
    MCP --> Agent
    Agent --> Tools["app/tools.py consent and write rules"]
    API --> Tools
    Tools --> Store["app/store.py Store"]
```

```mermaid
sequenceDiagram
    participant C as Client
    participant API as app/main.py
    participant A as MemoryAgent
    participant S as Store
    C->>API: POST /v1/conversations/turns
    API->>A: turn(customer, message)
    A->>S: consent check, then write granted facts
    A-->>API: reply, stored, skipped
    API-->>C: 200 TurnOut
```

```mermaid
stateDiagram-v2
    [*] --> ExtractFacts
    ExtractFacts --> CheckConsent: candidate fact
    ExtractFacts --> Reply: no candidates
    CheckConsent --> WriteMemory: consent granted
    CheckConsent --> Skipped: no consent
    WriteMemory --> CheckConsent: next fact
    Skipped --> CheckConsent: next fact
    WriteMemory --> Reply
    Skipped --> Reply
    Reply --> [*]
```

```mermaid
sequenceDiagram
    participant Host as MCP host
    participant Srv as app/mcp_server.py
    participant Tools as app/tools.py
    Host->>Srv: memory.write (role, customer_id, message)
    Srv->>Tools: authorize(role, write_memory)
    Tools-->>Srv: allowed or PermissionError
    Srv-->>Host: reply or tool error
```

- [Architecture](docs/architecture.md)
- [Request flow](docs/request-flow.md)
- [Agentic flow](docs/agentic-flow.md)
- [MCP and agent invocations](docs/mcp-agent-invocations.md)

## Run with Docker Compose

```
docker compose up --build
curl -X POST -H 'X-Role: customer' -H 'X-Customer-Id: CUST-A1' -H 'Content-Type: application/json' \
  -d '{"scope":"preferences","granted":true}' http://localhost:19040/v1/consents
curl -X POST -H 'X-Role: agent' -H 'X-Customer-Id: CUST-A1' -H 'Content-Type: application/json' \
  -d '{"message":"I prefer email."}' http://localhost:19040/v1/conversations/turns
```

Postgres (pgvector image; no vector columns are needed) listens on port 25040. The demo database
password in `docker-compose.yml` is local only.

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **28 passed**. Line coverage of `app/`: **86%** overall; **89%** excluding `app/aws.py`
(AWS adapter, excluded by convention; no unit tests).

Acceptance criteria covered by tests:
- no item is stored without consent (`test_no_item_is_stored_without_consent`, `test_turn_drops_fact_without_consent_and_says_so`)
- expired items are gone within 24 hours of expiry (`test_expired_items_are_gone_within_24_hours_of_expiry`; the test runs the job 23 hours after expiry, so the job must run at least daily)
- deletion removes all items for the customer, end to end (`test_deletion_removes_all_items_for_the_customer`, `test_customer_deletes_own_items_and_gets_window_result`)
- encryption uses a per-tenant KMS key: checked as the recorded alias per tenant (`test_encryption_uses_the_tenant_key`). The key is not used to encrypt anything in the offline store; see Not exercised.
- safety: every read and delete logged; contact details masked before storage; a customer cannot delete another customer; agent cannot read audit

## Docker verification (measured)

- `GET /health/live` returned `{"status":"ok"}`.
- Consent recorded (201); an agent turn with "I prefer email." stored 1 item (`Prefers email`, key alias `alias/memory-tenant-retail`).
- `GET /v1/memories` (customer) returned that item.
- `DELETE /v1/customers/CUST-A1/memories` returned `removed: 1, within_window: true`; the audit log shows `read` and `delete` entries with a hashed customer reference.

Note: `within_window` is computed from the request and completion timestamps. The offline delete is synchronous, so it is always true here; the real 24-hour target needs the asynchronous path in AWS.

## Not exercised

- `app/aws.py` (DynamoDB with TTL) is not called by tests or by the compose check.
- AWS KMS: the per-tenant key is recorded as an alias only. Nothing calls KMS, so the per-tenant KMS encryption check is not verified against AWS.
- Amazon Cognito (customer identity; the header stands in for it), AWS Lambda (retention job), Amazon EventBridge Scheduler and AWS CloudTrail are not called in code.
- The 24-hour expiry and deletion targets under real DynamoDB TTL timing and real schedules.
- Load and concurrency (no test).
