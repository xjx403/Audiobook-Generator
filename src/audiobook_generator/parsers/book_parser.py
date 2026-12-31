"""Unified TXT (auto-encoding), Markdown, and EPUB book parser with smart chapter detection."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup
from charset_normalizer import from_bytes
from pydantic import BaseModel, Field

# Covers Chinese web novels ("第一章", "第12回", "序章", "楔子", "番外") & English ("Chapter 1", "Prologue")
DEFAULT_CHAPTER_PATTERN = re.compile(
    r'^\s*('
    r'(?:第[零一二三四五六七八九十百千万两〇0-9]+[章回卷节集部篇话](?:[\s：:.\-—·].*)?)'
    r'|(?:(?:序章|序言|前言|楔子|引子|尾声|终章|后记|番外)(?:[\s：:.\-—·0-9一二三四五六七八九十].*)?)'
    r'|(?:(?:Chapter|CHAPTER|Part|PART)\s+(?:[0-9]+|[IVXLCDM]+)(?:[\s:.\-—].*)?)'
    r'|(?:(?:Prologue|PROLOGUE|Epilogue|EPILOGUE)(?:[\s:.\-—].*)?)'
    r')\s*$'
)

_MD_HEADING_RE = re.compile(r'^\s{0,3}(#{1,3})\s+(.+?)\s*#*\s*$')


class Chapter(BaseModel):
    """A single parsed chapter of a book."""

    index: int = Field(ge=1)
    title: str
    content: str
    char_count: int = 0
    enabled: bool = True

    def model_post_init(self, __context: object) -> None:
        self.char_count = len(self.content.strip())


class ParsedBook(BaseModel):
    """Normalized book structure produced from TXT, Markdown, or EPUB."""

    title: str
    author: str = "Unknown Author"
    source_format: str = "txt"
    cover_bytes: Optional[bytes] = Field(default=None, exclude=True)
    chapters: list[Chapter] = Field(default_factory=list)

    @property
    def total_chars(self) -> int:
        return sum(ch.char_count for ch in self.chapters)


def decode_text_bytes(raw: bytes) -> str:
    """Decode raw bytes trying UTF-8 BOM, UTF-8, GB18030 (Chinese novels), UTF-16, then charset-normalizer."""
    if not raw:
        return ""

    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")

    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue

    match = from_bytes(raw).best()
    if match is not None:
        return str(match)
    return raw.decode("utf-8", errors="replace")


def _clean_markdown_prose(text: str) -> str:
    """Strip Markdown formatting so TTS reads clean natural prose."""
    text = re.sub(r'```[\s\S]*?```', '', text)
    text = re.sub(r'!\[[^\]]*\]\([^)]+\)', '', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'[*_~`]+', '', text)
    text = re.sub(r'^\s*>\s?', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*[-*+]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def parse_text_string(
    text: str,
    book_title: str = "Untitled Book",
    source_format: str = "txt",
    custom_regex: str | None = None,
) -> ParsedBook:
    """Parse plain text or Markdown into structured chapters."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return ParsedBook(title=book_title, source_format=source_format, chapters=[])

    if source_format == "md" and not custom_regex:
        return _parse_markdown(normalized, book_title)

    pattern = re.compile(custom_regex) if custom_regex else DEFAULT_CHAPTER_PATTERN
    lines = normalized.split("\n")

    raw_chapters: list[tuple[str, list[str]]] = []
    preamble: list[str] = []
    current_title: str | None = None
    current_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped and len(stripped) <= 90 and pattern.match(stripped):
            if current_title is not None:
                raw_chapters.append((current_title, current_lines))
            current_title = stripped
            current_lines = []
        else:
            if current_title is None:
                preamble.append(line)
            else:
                current_lines.append(line)

    if current_title is not None:
        raw_chapters.append((current_title, current_lines))

    chapters: list[Chapter] = []
    preamble_text = "\n".join(preamble).strip()

    if not raw_chapters:
        # No explicit chapter headings found: split into single chapter (or auto-section if huge)
        if len(normalized) <= 12000:
            chapters.append(Chapter(index=1, title=book_title, content=normalized))
        else:
            paras = [p.strip() for p in re.split(r'\n{2,}', normalized) if p.strip()]
            buf: list[str] = []
            buf_len = 0
            part_idx = 1
            for p in paras:
                if buf and buf_len + len(p) > 6000:
                    chapters.append(Chapter(index=part_idx, title=f"第{part_idx}节", content="\n\n".join(buf)))
                    part_idx += 1
                    buf = [p]
                    buf_len = len(p)
                else:
                    buf.append(p)
                    buf_len += len(p)
            if buf:
                chapters.append(Chapter(index=part_idx, title=f"第{part_idx}节", content="\n\n".join(buf)))
    else:
        idx = 1
        if len(preamble_text) >= 40:
            chapters.append(Chapter(index=idx, title="序言", content=preamble_text))
            idx += 1
        for title, body_lines in raw_chapters:
            body = "\n".join(body_lines).strip()
            chapters.append(Chapter(index=idx, title=title, content=body))
            idx += 1

    return ParsedBook(title=book_title, source_format=source_format, chapters=chapters)


def _parse_markdown(text: str, book_title: str) -> ParsedBook:
    """Split Markdown by heading levels and strip markdown syntax."""
    lines = text.split("\n")
    sections: list[tuple[str, list[str]]] = []
    current_title: str | None = None
    current_lines: list[str] = []
    detected_book_title = book_title

    for line in lines:
        m = _MD_HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            heading = m.group(2).strip()
            if level == 1 and current_title is None and not current_lines and not sections:
                detected_book_title = heading
                current_title = heading
                continue
            if current_title is not None:
                sections.append((current_title, current_lines))
            current_title = heading
            current_lines = []
        else:
            current_lines.append(line)

    if current_title is not None:
        sections.append((current_title, current_lines))

    chapters: list[Chapter] = []
    idx = 1
    for title, body_lines in sections:
        body = _clean_markdown_prose("\n".join(body_lines))
        if body or len(sections) == 1:
            chapters.append(Chapter(index=idx, title=title, content=body))
            idx += 1

    if not chapters:
        clean = _clean_markdown_prose(text)
        chapters.append(Chapter(index=1, title=detected_book_title, content=clean))

    return ParsedBook(title=detected_book_title, source_format="md", chapters=chapters)


def parse_epub_file(file_path: Path) -> ParsedBook:
    """Parse an EPUB file into chapters, metadata, and optional cover image bytes."""
    import ebooklib
    from ebooklib import epub

    book = epub.read_epub(str(file_path))
    title_meta = book.get_metadata("DC", "title")
    author_meta = book.get_metadata("DC", "creator")

    title = title_meta[0][0] if title_meta else file_path.stem
    author = author_meta[0][0] if author_meta else "Unknown Author"

    cover_bytes: bytes | None = None
    for item in book.get_items_of_type(ebooklib.ITEM_COVER):
        cover_bytes = item.get_content()
        break
    if cover_bytes is None:
        for item in book.get_items_of_type(ebooklib.ITEM_IMAGE):
            if "cover" in (item.get_name() or "").lower():
                cover_bytes = item.get_content()
                break

    # Build spine-ordered document list
    spine_ids = [item_id for item_id, _ in book.spine]
    items_by_id = {item.get_id(): item for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT)}
    ordered_docs = [items_by_id[sid] for sid in spine_ids if sid in items_by_id]
    if not ordered_docs:
        ordered_docs = list(book.get_items_of_type(ebooklib.ITEM_DOCUMENT))

    chapters: list[Chapter] = []
    idx = 1
    for doc in ordered_docs:
        soup = BeautifulSoup(doc.get_content(), "html.parser")
        for tag in soup(["script", "style", "nav"]):
            tag.decompose()

        heading_tag = soup.find(["h1", "h2", "h3", "title"])
        ch_title = heading_tag.get_text(" ", strip=True) if heading_tag else f"Chapter {idx}"
        if heading_tag and heading_tag.name in ("h1", "h2", "h3"):
            heading_tag.decompose()

        paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all(["p", "div", "li"])]
        paragraphs = [p for p in paragraphs if p]
        content = "\n\n".join(paragraphs) if paragraphs else soup.get_text("\n", strip=True)
        content = re.sub(r'\n{3,}', '\n\n', content).strip()

        if len(content) < 15:
            continue

        chapters.append(Chapter(index=idx, title=ch_title or f"Chapter {idx}", content=content))
        idx += 1

    return ParsedBook(
        title=title,
        author=author,
        source_format="epub",
        cover_bytes=cover_bytes,
        chapters=chapters,
    )


def parse_book_file(file_path: Path | str, custom_regex: str | None = None) -> ParsedBook:
    """Parse a `.txt`, `.md`, or `.epub` book from disk."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Book file not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".epub":
        return parse_epub_file(path)

    raw = path.read_bytes()
    text = decode_text_bytes(raw)
    fmt = "md" if suffix in (".md", ".markdown") else "txt"
    return parse_text_string(text, book_title=path.stem, source_format=fmt, custom_regex=custom_regex)
