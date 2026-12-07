"""Shared query scoring helpers across memory repository backends."""

from ..models.memory import MemoryRecord


def tokenize_query(query: str | None) -> list[str]:
    """Split an optional search string into normalized tokens."""
    return [token.casefold() for token in (query or "").split() if token.strip()]


def matches_memory_query(memory: MemoryRecord, tokens: list[str]) -> int:
    """Count matching query tokens across searchable memory fields."""
    haystack = " ".join(
        [
            memory.title,
            memory.content_ta,
            memory.content_en or "",
            " ".join(memory.tags),
        ]
    ).casefold()
    return sum(1 for token in tokens if token in haystack)
