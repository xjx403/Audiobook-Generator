"""Smart CJK + English punctuation-aware text chunker and safe filename helpers."""

from __future__ import annotations

import re

# Sentence boundary regex supporting Chinese & English terminal punctuation + optional closing quotes
_SENTENCE_SPLIT_RE = re.compile(
    r'(?<=[。！？!?…])(?:[”’"\'》」』）\)]+)?\s*|(?<=\.)(?:["\'\)\]]+)?\s+(?=[A-Z"\'\(\[])'
)
_CLAUSE_SPLIT_RE = re.compile(r'(?<=[；;，,、：:])\s*')
_ILLEGAL_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_MULTISPACE_RE = re.compile(r'\s+')


def sanitize_filename(name: str, max_len: int = 80) -> str:
    """Return a cross-platform safe filename stem."""
    cleaned = _ILLEGAL_FILENAME_RE.sub("_", name.strip())
    cleaned = _MULTISPACE_RE.sub("_", cleaned).strip("._ ")
    if not cleaned:
        cleaned = "untitled"
    return cleaned[:max_len].rstrip("._ ") or "untitled"


def format_chapter_filename(index: int, title: str, ext: str = "mp3") -> str:
    """Format a zero-padded sortable chapter filename such as `0001_第一章_风起青萍.mp3`."""
    safe_title = sanitize_filename(title)
    clean_ext = ext.lstrip(".")
    return f"{index:04d}_{safe_title}.{clean_ext}"


def _split_oversized_sentence(sentence: str, max_chars: int) -> list[str]:
    """Split a single sentence longer than max_chars by clause punctuation, then hard slice."""
    if len(sentence) <= max_chars:
        return [sentence]

    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(sentence) if c.strip()]
    pieces: list[str] = []
    current = ""

    for clause in clauses:
        if len(clause) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            # Hard slice on word boundary if space exists, else character boundary
            start = 0
            while start < len(clause):
                end = min(start + max_chars, len(clause))
                if end < len(clause):
                    ws = clause.rfind(" ", start, end)
                    if ws > start + max_chars // 2:
                        end = ws
                part = clause[start:end].strip()
                if part:
                    pieces.append(part)
                start = end
        elif not current:
            current = clause
        elif len(current) + len(clause) <= max_chars:
            sep = " " if _needs_space(current, clause) else ""
            current = f"{current}{sep}{clause}"
        else:
            pieces.append(current)
            current = clause

    if current:
        pieces.append(current)
    return pieces


def _needs_space(left: str, right: str) -> bool:
    """Insert a space only when joining ASCII alphanumeric tokens."""
    if not left or not right:
        return False
    return left[-1].isascii() and left[-1].isalnum() and right[0].isascii() and right[0].isalnum()


def smart_chunk_text(text: str, max_chars: int = 450) -> list[str]:
    """Split Chinese or English prose into natural TTS-sized chunks without breaking sentences."""
    if not text or not text.strip():
        return []
    if max_chars < 40:
        max_chars = 40

    paragraphs = [p.strip() for p in re.split(r'\r?\n+', text) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(para) if s.strip()]
        if not sentences:
            continue

        expanded: list[str] = []
        for s in sentences:
            expanded.extend(_split_oversized_sentence(s, max_chars))

        for seg in expanded:
            if not current:
                current = seg
            else:
                joiner = " " if _needs_space(current, seg) else ""
                if len(current) + len(joiner) + len(seg) <= max_chars:
                    current = f"{current}{joiner}{seg}"
                else:
                    chunks.append(current)
                    current = seg

        # Prefer flushing paragraph boundary when chunk is already substantial
        if current and len(current) >= int(max_chars * 0.72):
            chunks.append(current)
            current = ""

    if current:
        chunks.append(current)

    return chunks
