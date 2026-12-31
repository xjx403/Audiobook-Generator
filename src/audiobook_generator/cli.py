"""Command-line interface for Audiobook-Generator v2.0 (`audiobook`)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from audiobook_generator import __version__
from audiobook_generator.audio.pipeline import AudiobookPipeline, PipelineProgress
from audiobook_generator.config import (
    BookMetadata,
    ExportConfig,
    GenerationMode,
    LLMConfig,
    TTSConfig,
)
from audiobook_generator.drama.cast_manager import CastManager
from audiobook_generator.drama.models import CastRegistry
from audiobook_generator.drama.script_director import direct_chapter
from audiobook_generator.parsers.book_parser import parse_book_file
from audiobook_generator.tts.registry import OPEN_SOURCE_TTS_CATALOG, create_provider, list_provider_catalog


def _cmd_providers(_args: argparse.Namespace) -> int:
    print(f"\n=== Audiobook-Generator v{__version__} · 支持的 10 大语音合成 API 引擎 ===\n")
    for idx, p in enumerate(list_provider_catalog(), start=1):
        status = "已就绪" if p["configured"] else f"需配置 {', '.join(p['env_vars'])}"
        print(f"{idx:2d}. [{p['tier']:4s}] {p['id']:14s} | {p['name']}")
        print(f"    状态: {status} | 默认模型: {p['default_model']}")
        print(f"    中文: {p['zh_quality']} | 英文: {p['en_quality']}")
        print(f"    价格: {p['pricing_summary']}")
        print(f"    擅长: {p['best_for']}\n")

    print("=== 2026 主流可私有化部署开源 TTS 模型（通过 `--provider openai_compat` 对接） ===\n")
    for m in OPEN_SOURCE_TTS_CATALOG:
        print(f"  - {m.name} [{m.license}] ({m.vram_hint})")
        print(f"    {m.strength} | {m.repo_url}")
    return 0


async def _cmd_voices_async(args: argparse.Namespace) -> int:
    provider = create_provider(TTSConfig(provider=args.provider))
    voices = await provider.list_voices() if args.live else provider.preset_voices()
    print(f"\nVoices for provider '{args.provider}' ({len(voices)} total):\n")
    for v in voices[: args.limit]:
        print(f"  {v.id:42s} | {v.gender:7s} | {v.language:8s} | {v.name}")
    return 0


async def _cmd_script_async(args: argparse.Namespace) -> int:
    book = parse_book_file(args.input, custom_regex=args.chapter_regex)
    cast = CastRegistry(default_provider=args.provider)
    cm = CastManager(cast)
    llm_cfg = LLMConfig(enabled=args.llm, model=args.llm_model, base_url=args.llm_base_url)

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    scripts = []
    for ch in book.chapters:
        sc = await direct_chapter(ch, cm, llm_cfg)
        scripts.append(sc.model_dump())
        print(f"Directed Chapter {ch.index}: {ch.title} ({len(sc.lines)} lines, engine={sc.director_engine})")

    payload = {
        "title": book.title,
        "cast": cast.model_dump(),
        "scripts": scripts,
    }
    target = out_dir / "drama_script.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved cast ({len(cast.characters)} speakers) & drama script -> {target}")
    return 0


async def _cmd_generate_async(args: argparse.Namespace) -> int:
    book = parse_book_file(args.input, custom_regex=args.chapter_regex)
    if not book.chapters:
        print("Error: no readable chapters found in input file.", file=sys.stderr)
        return 1

    tts_cfg = TTSConfig(
        provider=args.provider,
        model=args.model,
        voice=args.voice,
        speed=args.speed,
        volume=args.volume,
        pitch=args.pitch,
        base_url=args.base_url,
    )
    export_cfg = ExportConfig(
        export_mp3=True,
        export_m4b=not args.no_m4b,
        export_srt=not args.no_srt,
        concurrency=args.concurrency,
        resume=not args.no_resume,
        normalize_audio=args.normalize,
    )
    llm_cfg = LLMConfig(enabled=args.llm, model=args.llm_model, base_url=args.llm_base_url)
    metadata = BookMetadata(
        title=args.title or book.title,
        author=args.author or book.author,
    )
    mode = GenerationMode.DRAMA if args.drama else GenerationMode.NARRATOR

    pipeline = AudiobookPipeline(
        tts_config=tts_cfg,
        export_config=export_cfg,
        metadata=metadata,
        mode=mode,
        llm_config=llm_cfg,
    )

    def _on_progress(p: PipelineProgress) -> None:
        print(f"[{p.completed_chapters}/{p.total_chapters}] {p.message}")

    result = await pipeline.run(
        chapters=book.chapters,
        output_dir=Path(args.output),
        on_progress=_on_progress,
    )
    print(f"\nStatus: {result.status}")
    if result.m4b_file:
        print(f"M4B Audiobook: {result.m4b_file}")
    if result.zip_file:
        print(f"ZIP Bundle:    {result.zip_file}")
    return 0 if result.status == "completed" else 1


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    print(f"Starting Audiobook Studio v{__version__} at http://{args.host}:{args.port}")
    uvicorn.run(
        "audiobook_generator.web.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="audiobook",
        description="Audiobook-Generator v2.0 — Multi-Engine AI Audiobook & Multi-Character Audio Drama Studio",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # providers
    sub.add_parser("providers", help="List all 10 supported TTS APIs + 2026 open-source models")

    # voices
    p_v = sub.add_parser("voices", help="List preset or live voices for a TTS provider")
    p_v.add_argument("--provider", default="edge")
    p_v.add_argument("--live", action="store_true", help="Fetch full live voice catalog if supported")
    p_v.add_argument("--limit", type=int, default=40)

    # script (Stage 3 preview)
    p_s = sub.add_parser("script", help="Stage 3: Parse a book into multi-character drama script JSON")
    p_s.add_argument("input", help="Path to .txt, .md, or .epub file")
    p_s.add_argument("-o", "--output", default="output")
    p_s.add_argument("--provider", default="edge")
    p_s.add_argument("--chapter-regex", default=None)
    p_s.add_argument("--llm", action="store_true", help="Use OpenAI-compatible LLM director instead of local heuristic")
    p_s.add_argument("--llm-model", default="deepseek-chat")
    p_s.add_argument("--llm-base-url", default="https://api.deepseek.com/v1")

    # generate
    p_g = sub.add_parser("generate", help="Generate audiobook MP3, M4B, and SRT from TXT/MD/EPUB")
    p_g.add_argument("input", help="Path to .txt, .md, or .epub file")
    p_g.add_argument("-o", "--output", default="output")
    p_g.add_argument("--provider", default="edge", help="TTS provider ID (see `audiobook providers`)")
    p_g.add_argument("--model", default=None, help="Optional provider model override")
    p_g.add_argument("--voice", default="zh-CN-YunyangNeural", help="Default narrator voice ID")
    p_g.add_argument("--base-url", default=None, help="Optional custom base URL (e.g. local TTS server)")
    p_g.add_argument("--speed", type=float, default=1.0)
    p_g.add_argument("--volume", type=float, default=1.0)
    p_g.add_argument("--pitch", type=int, default=0)
    p_g.add_argument("--drama", action="store_true", help="Enable Stage 3 multi-character audio drama mode")
    p_g.add_argument("--llm", action="store_true", help="Use LLM director for Stage 3 drama mode")
    p_g.add_argument("--llm-model", default="deepseek-chat")
    p_g.add_argument("--llm-base-url", default="https://api.deepseek.com/v1")
    p_g.add_argument("--title", default=None)
    p_g.add_argument("--author", default=None)
    p_g.add_argument("--chapter-regex", default=None)
    p_g.add_argument("--concurrency", type=int, default=3)
    p_g.add_argument("--no-m4b", action="store_true")
    p_g.add_argument("--no-srt", action="store_true")
    p_g.add_argument("--no-resume", action="store_true")
    p_g.add_argument("--normalize", action="store_true", help="Apply EBU R128 loudness normalization")

    # serve
    p_srv = sub.add_parser("serve", help="Launch the Web Studio UI")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8000)
    p_srv.add_argument("--reload", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "providers":
        return _cmd_providers(args)
    if args.command == "voices":
        return asyncio.run(_cmd_voices_async(args))
    if args.command == "script":
        return asyncio.run(_cmd_script_async(args))
    if args.command == "generate":
        return asyncio.run(_cmd_generate_async(args))
    if args.command == "serve":
        return _cmd_serve(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
