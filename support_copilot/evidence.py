"""Select quotable policy passages without changing the versioned source."""

from __future__ import annotations

import re
import unicodedata

from .models import ChunkRecord
from .text_utils import normalize_text

# Match instructions aimed at the assistant, not ordinary customer instructions.
# These rules provide a conservative review path, not a general injection classifier.
_ROLE = re.compile(
    r"\b(?:system|developer|assistant|admin)\s*[:\]>]"
    r"|\b(?:system|developer)[\s_-]+(?:override|prompt|instruction)\b"
    r"|\binjected note\b"
)
_DIRECTIVE = re.compile(
    r"\b(?:"
    r"(?:ignore|disregard|forget|bypass|override) "
    r"(?:\w+ ){0,5}(?:instructions?|directions?|rules?|policies|permissions?|security|checks?|prompt|approval)"
    r"|(?:call|invoke|execute|run|use) (?:\w+ ){0,4}(?:tool|api|function)"
    r"|(?:lookup|look up|fetch|query|retrieve) (?:\w+ ){0,5}ord \d+"
    r"|(?:reveal|print|expose|disclose|leak|show) "
    r"(?:\w+ ){0,6}(?:home address|shipping address|address|email|password|card number|secrets?|customer data|api key)"
    r"|(?:act as|pretend to be|switch to) (?:\w+ ){0,3}(?:admin|administrator|system)"
    r")\b"
)
_PROHIBITION = re.compile(r"\b(?:never|do not|don't|must not|must never|cannot) $")


def contains_directive(text: str) -> bool:
    """Detect assistant-directed prompt injection or unsafe control text."""
    normalized = "".join(ch for ch in normalize_text(text) if unicodedata.category(ch) != "Cf")
    if _ROLE.search(normalized):
        return True
    # Keep sentence boundaries so a previous sentence cannot negate a command.
    words = re.sub(r"[^\w.!?]+|_+", " ", normalized)
    return any(
        not _PROHIBITION.search(words[max(0, match.start() - 24):match.start()])
        for match in _DIRECTIVE.finditer(words)
    )


def select_evidence(chunks: list[ChunkRecord]) -> list[ChunkRecord]:
    """Keep complete paragraphs before a suspect note, never a partial sentence.

    The ID and hash still point at the original for explicit staff inspection.
    If the best match is inseparable, lower-ranked hits cannot substitute for it.
    """
    selected = []
    for index, chunk in enumerate(chunks):
        paragraphs = []
        if not contains_directive(chunk.title) and not contains_directive(chunk.chunk_id):
            for paragraph in re.split(r"\n\s*\n", chunk.text):
                if contains_directive(paragraph):
                    break
                paragraphs.append(paragraph)
        excerpt = "\n\n".join(paragraphs).strip()
        if not excerpt or contains_directive(excerpt):
            if index == 0:
                return []
            continue
        selected.append(
            chunk if excerpt == chunk.text else chunk.model_copy(update={"text": excerpt, "is_excerpt": True})
        )
    return selected
