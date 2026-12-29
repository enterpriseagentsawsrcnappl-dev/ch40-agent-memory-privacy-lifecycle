# Agentic Flow: Memory Agent Turn

This state diagram shows one turn of `MemoryAgent.turn` in `app/agent.py`, a plain loop with no LangGraph and no approval gate. Each candidate fact is checked against the customer's latest consent for its scope before any write, and facts without consent are skipped and noted in the trace. The reply is built after the loop and is masked before it is returned.

```mermaid
stateDiagram-v2
    [*] --> ExtractFacts
    ExtractFacts --> NoFacts: no candidates
    ExtractFacts --> CheckConsent: next candidate fact
    CheckConsent --> WriteMemory: consent granted for scope
    CheckConsent --> Skipped: no granted consent
    WriteMemory --> CheckConsent: next fact
    Skipped --> CheckConsent: next fact
    WriteMemory --> Reply: no more facts
    Skipped --> Reply: no more facts
    NoFacts --> Reply
    Reply --> [*]
```
