from tests.unit.conftest import NOW
from app.tools import record_consent


def test_turn_stores_preference_when_consent_is_granted(store, consented):
    result = consented.turn("CUST-A1", "I prefer email contact.", NOW)
    assert result.stored == 1 and "stored:preferences" in result.trace


def test_turn_drops_fact_without_consent_and_says_so(store, agent):
    result = agent.turn("CUST-A1", "I prefer email contact.", NOW)
    assert result.stored == 0 and result.skipped == 1 and "no_consent:preferences" in result.trace
    assert store.list("memory") == []


def test_withdrawn_consent_stops_new_memories(store, consented):
    record_consent(store, "CUST-A1", "preferences", False, NOW)
    assert consented.turn("CUST-A1", "I prefer calls.", NOW).stored == 0


def test_turn_without_facts_replies_without_storing(consented, store):
    result = consented.turn("CUST-A1", "Hello there.", NOW)
    assert result.stored == 0 and "nothing to remember" in result.reply
