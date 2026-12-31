"""Tests for TXT (UTF-8 / GB18030), Markdown, EPUB parsers and CJK/EN smart text chunker."""

from __future__ import annotations

from pathlib import Path

from ebooklib import epub

from audiobook_generator.parsers import (
    decode_text_bytes,
    format_chapter_filename,
    parse_book_file,
    parse_text_string,
    sanitize_filename,
    smart_chunk_text,
)


def test_decode_gb18030_and_utf8() -> None:
    sample = "第一章 风起青萍之末\n这是一个GBK编码的中文网文测试。你好，世界！"
    assert decode_text_bytes(sample.encode("gb18030")) == sample
    assert decode_text_bytes(sample.encode("utf-8-sig")) == sample
    assert decode_text_bytes(sample.encode("utf-8")) == sample


def test_parse_chinese_and_english_chapters() -> None:
    zh_novel = """序言
这是故事开始前的背景介绍，超过四十个字符以便被自动识别为独立序言章节内容，确保不会丢失任何正文。

第一章 初入江湖
林渊推开木门，风雪扑面而来。

第二章 暗潮涌动
“谁在外面？”他沉声问道。
"""
    book = parse_text_string(zh_novel, book_title="测试武侠")
    assert len(book.chapters) == 3
    assert book.chapters[0].title == "序言"
    assert book.chapters[1].title == "第一章 初入江湖"
    assert book.chapters[2].title == "第二章 暗潮涌动"

    en_novel = """Chapter 1 The Storm
Rain pounded against the window.

Chapter 2 The Letter
"Open it," she whispered.
"""
    en_book = parse_text_string(en_novel, book_title="Storm")
    assert len(en_book.chapters) == 2
    assert en_book.chapters[0].title == "Chapter 1 The Storm"


def test_parse_markdown_strips_syntax() -> None:
    md = """# 商业拆解手册

## 第一章 流量来源
这是一个**加粗**和[链接](https://example.com)的段落。
```python
print("ignored")
```

## 第二章 交付闭环
> 引用文字也会被清理干净。
"""
    book = parse_text_string(md, book_title="Fallback", source_format="md")
    assert book.title == "商业拆解手册"
    assert len(book.chapters) == 2
    assert "加粗" in book.chapters[0].content
    assert "**" not in book.chapters[0].content
    assert "print(" not in book.chapters[0].content


def test_parse_epub_file(tmp_path: Path) -> None:
    book = epub.EpubBook()
    book.set_identifier("id12345")
    book.set_title("EPUB Test Book")
    book.set_language("zh")
    book.add_author("Test Author")

    c1 = epub.EpubHtml(title="第一章", file_name="chap_01.xhtml", lang="zh")
    c1.content = "<html><body><h1>第一章 启程</h1><p>这是一段足够长的电子书测试正文内容，用于验证解析。</p></body></html>"
    c2 = epub.EpubHtml(title="第二章", file_name="chap_02.xhtml", lang="zh")
    c2.content = "<html><body><h1>第二章 抵达</h1><p>夜幕降临，列车缓缓驶入站台，灯火通明。</p></body></html>"
    book.add_item(c1)
    book.add_item(c2)
    book.spine = ["nav", c1, c2]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())

    epub_path = tmp_path / "sample.epub"
    epub.write_epub(str(epub_path), book)

    parsed = parse_book_file(epub_path)
    assert parsed.title == "EPUB Test Book"
    assert parsed.author == "Test Author"
    assert len(parsed.chapters) == 2
    assert parsed.chapters[0].title == "第一章 启程"
    assert "电子书测试正文" in parsed.chapters[0].content


def test_smart_chunk_text_cjk_no_spaces() -> None:
    # Continuous Chinese text without ANY spaces — old generator.py completely broke on this!
    sentence = "风雪夜归人，长剑出鞘的刹那，整个茶楼鸦雀无声，众人皆惊。"
    long_text = sentence * 30  # ~870 chars, 0 spaces
    chunks = smart_chunk_text(long_text, max_chars=200)
    assert len(chunks) >= 4
    assert all(len(c) <= 200 for c in chunks)
    # No content dropped
    assert "".join(chunks) == long_text


def test_filename_sanitization_and_zero_padding() -> None:
    assert sanitize_filename('第一章: 谁是"凶手"? / 测试*') == "第一章__谁是_凶手____测试"
    assert format_chapter_filename(2, "第二章: 测试/标题") == "0002_第二章__测试_标题.mp3"
    assert format_chapter_filename(10, "第十章") > format_chapter_filename(2, "第二章")
