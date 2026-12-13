"""Vietnamese text normalization, hashing, and paragraph/heading chunking."""

from __future__ import annotations

import hashlib
import re
import unicodedata

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
_HEADING_SPLIT_RE = re.compile(r"\n(?=#+\s)")


def normalize_vi(text: str) -> str:
    """Normalize case and strip Vietnamese diacritics for lexical retrieval."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.replace("đ", "d").replace("Đ", "d")
    decomposed = unicodedata.normalize("NFD", normalized)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.lower()


def tokenize_vi(text: str) -> list[str]:
    """Tokenize normalized Vietnamese/alphanumeric text into unigrams."""
    norm = normalize_vi(text)
    tokens: list[str] = []
    for tok in _TOKEN_RE.findall(norm):
        tokens.append(tok)
        # Also emit sub-parts for hyphenated order/product codes (e.g. ord-1001, pro-x1).
        if "-" in tok or "_" in tok:
            for part in re.split(r"[-_]+", tok):
                if part and part != tok:
                    tokens.append(part)
    return tokens


def tokenize_bm25(text: str) -> list[str]:
    """Emit unigrams plus adjacent bigrams so Vietnamese 2-syllable compounds match accurately."""
    unigrams = tokenize_vi(text)
    if len(unigrams) < 2:
        return unigrams
    bigrams = [f"{unigrams[i]}_{unigrams[i + 1]}" for i in range(len(unigrams) - 1)]
    return unigrams + bigrams


def compute_content_hash(text: str) -> str:
    """Return deterministic SHA-256 prefix for content versioning."""
    canonical = unicodedata.normalize("NFKC", text).strip()
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def make_chunk_id(
    tenant_id: str,
    doc_id: str,
    version: int,
    chunk_index: int,
    chunk_text: str,
) -> str:
    """Build deterministic chunk ID bound to tenant, doc, version, position, and hash."""
    chunk_hash = compute_content_hash(chunk_text)[:8]
    return f"{tenant_id}__{doc_id}__v{version}__c{chunk_index:02d}__{chunk_hash}"


def _split_long_block(block: str, max_chars: int) -> list[str]:
    """Split a block exceeding max_chars cleanly on word boundaries."""
    words = block.split()
    if not words:
        return []
    parts: list[str] = []
    current: list[str] = []
    current_len = 0
    for word in words:
        added = len(word) + (1 if current else 0)
        if current and current_len + added > max_chars:
            parts.append(" ".join(current))
            current = [word]
            current_len = len(word)
        else:
            current.append(word)
            current_len += added
    if current:
        parts.append(" ".join(current))
    return parts


def chunk_document(content: str, max_chars: int = 1200) -> list[str]:
    """Split document text by blank lines/headings and wrap oversized paragraphs at word boundaries."""
    cleaned = unicodedata.normalize("NFKC", content).replace("\r\n", "\n").strip()
    if not cleaned:
        return []

    raw_sections = [sec.strip() for sec in _HEADING_SPLIT_RE.split(cleaned) if sec.strip()]
    paragraphs: list[str] = []
    for section in raw_sections:
        for para in re.split(r"\n\s*\n+", section):
            para = para.strip()
            if para:
                paragraphs.append(para)

    chunks: list[str] = []
    buffer = ""
    for para in paragraphs:
        if len(para) > max_chars:
            if buffer:
                chunks.append(buffer)
                buffer = ""
            chunks.extend(_split_long_block(para, max_chars=max_chars))
            continue

        candidate = f"{buffer}\n\n{para}" if buffer else para
        if len(candidate) <= max_chars:
            buffer = candidate
        else:
            chunks.append(buffer)
            buffer = para

    if buffer:
        chunks.append(buffer)
    return chunks
