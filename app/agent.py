"""Memory agent: one conversation turn. Plain loop (no LangGraph; no approval gate in this PRD).

Steps: extract candidate facts -> for each fact, check the consent for its scope -> write the memory
(only if consent is granted) -> reply. A fact without consent is dropped and the trace says so.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.config import Settings
from app.llm import OfflineFactExtractor
from app.store import Store
from app.tools import has_consent, mask, write_memory


@dataclass
class TurnResult:
    reply: str
    stored: int
    skipped: int
    trace: list[str] = field(default_factory=list)


class MemoryAgent:
    def __init__(self, store: Store, extractor: OfflineFactExtractor, settings: Settings) -> None:
        self._store = store
        self._extractor = extractor
        self._settings = settings

    def turn(self, customer_id: str, message: str, now: datetime) -> TurnResult:
        trace = [f"extractor:{self._extractor.name}"]
        facts = self._extractor.extract(message)
        trace.append(f"candidates:{len(facts)}")
        stored = skipped = 0
        for scope, text in facts:
            if not has_consent(self._store, customer_id, scope):
                skipped += 1
                trace.append(f"no_consent:{scope}")
                continue
            write_memory(self._store, customer_id, scope, text, now, self._settings.retention_days)
            stored += 1
            trace.append(f"stored:{scope}")
        reply = (f"Noted {stored} preference(s) for you." if stored
                 else "I did not store anything. Give consent for preferences to keep them.")
        if not facts:
            reply = "Thanks, I have nothing to remember from that."
        trace.append("reply")
        return TurnResult(reply=mask(reply), stored=stored, skipped=skipped, trace=trace)
