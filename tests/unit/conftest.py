from datetime import datetime, timezone

import pytest

from app.agent import MemoryAgent
from app.config import Settings
from app.llm import build_extractor
from app.seed import seed
from app.store import MemoryStore
from app.tools import record_consent

NOW = datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    return s


@pytest.fixture
def settings():
    return Settings(retention_days=30)


@pytest.fixture
def agent(store, settings):
    return MemoryAgent(store, build_extractor(), settings)


@pytest.fixture
def consented(store, agent):
    record_consent(store, "CUST-A1", "preferences", True, NOW)
    return agent
