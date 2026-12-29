"""Fact extraction for the memory agent. Rule-based and deterministic (see tools.extract_facts).

No LLM adapter is included: a model may only *propose* facts; the consent check and the write are
enforced in the agent and the tools, never by the model.
"""

from __future__ import annotations

from app.tools import extract_facts


class OfflineFactExtractor:
    name = "offline-rules-v1"

    def extract(self, message: str) -> list[tuple[str, str]]:
        return extract_facts(message)


def build_extractor() -> OfflineFactExtractor:
    return OfflineFactExtractor()
