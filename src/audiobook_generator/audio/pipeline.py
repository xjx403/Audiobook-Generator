"""Async Audiobook & Audio Drama generation pipeline with concurrency, retries, and checkpoint/resume."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Callable, Optional

from pydantic import BaseModel, Field

from audiobook_generator.audio.exporter import (
    SubtitleEntry,
    create_export_zip,
    export_m4b_audiobook,
    tag_mp3,
    write_srt,
)
from audiobook_generator.audio.ffmpeg_utils import (
    concat_wavs_to_mp3,
    generate_silence_wav,
    normalize_to_wav,
)
from audiobook_generator.config import (
    BookMetadata,
    ExportConfig,
    GenerationMode,
    LLMConfig,
    TTSConfig,
)
from audiobook_generator.drama.cast_manager import CastManager
from audiobook_generator.drama.models import NARRATOR_SPEAKER, CastRegistry, ChapterScript, ScriptLine
from audiobook_generator.drama.script_director import build_narrator_script, direct_chapter
from audiobook_generator.parsers.book_parser import Chapter
from audiobook_generator.parsers.text_chunker import format_chapter_filename, sanitize_filename, smart_chunk_text
from audiobook_generator.tts.base import BaseTTSProvider, SynthesisRequest
from audiobook_generator.tts.registry import create_provider


class ChapterStatus(BaseModel):
    chapter_index: int
    title: str
    status: str = "pending"  # pending | running | completed | skipped | failed
    lines_total: int = 0
    lines_done: int = 0
    duration_ms: int = 0
    mp3_file: str | None = None
    srt_file: str | None = None
    error: str | None = None


class PipelineProgress(BaseModel):
    status: str = "idle"  # idle | running | completed | failed
    total_chapters: int = 0
    completed_chapters: int = 0
    current_chapter: str = ""
    message: str = ""
    chapters: list[ChapterStatus] = Field(default_factory=list)
    m4b_file: str | None = None
    zip_file: str | None = None


ProgressCallback = Callable[[PipelineProgress], None]


class AudiobookPipeline:
    """Orchestrates end-to-end TTS synthesis, multi-role drama rendering, resume, and packaging."""

    def __init__(
        self,
        tts_config: TTSConfig,
        export_config: ExportConfig,
        metadata: BookMetadata,
        mode: GenerationMode = GenerationMode.NARRATOR,
        llm_config: LLMConfig | None = None,
        cast_registry: CastRegistry | None = None,
    ) -> None:
        self.tts_config = tts_config
        self.export_config = export_config
        self.metadata = metadata
        self.mode = mode
        self.llm_config = llm_config or LLMConfig()
        self.cast_registry = cast_registry or CastRegistry(
            default_provider=tts_config.provider,
            narrator_voice=tts_config.voice,
        )
        self.cast_manager = CastManager(self.cast_registry)
        self._provider_cache: dict[str, BaseTTSProvider] = {}

    def _get_provider(self, provider_id: str | None = None) -> BaseTTSProvider:
        pid = provider_id or self.tts_config.provider
        if pid not in self._provider_cache:
            cfg = self.tts_config.model_copy(update={"provider": pid})
            self._provider_cache[pid] = create_provider(cfg)
        return self._provider_cache[pid]

    async def _synthesize_with_retry(
        self,
        provider: BaseTTSProvider,
        request: SynthesisRequest,
    ) -> tuple[bytes, str]:
        last_exc: Exception | None = None
        for attempt in range(self.export_config.max_retries):
            try:
                res = await provider.synthesize(request)
                return res.audio_bytes, res.audio_format
            except Exception as exc:
                last_exc = exc
                if attempt + 1 < self.export_config.max_retries:
                    await asyncio.sleep(0.8 * (2**attempt))
        raise RuntimeError(
            f"TTS failed after {self.export_config.max_retries} attempts "
            f"(provider={provider.META.id}, voice={request.voice}): {last_exc}"
        ) from last_exc

    async def synthesize_chapter(
        self,
        chapter: Chapter,
        output_dir: Path,
        chapter_script: ChapterScript | None = None,
        force: bool = False,
        on_line_done: Callable[[int, int], None] | None = None,
    ) -> ChapterStatus:
        """Render a single chapter into MP3 (+ optional SRT) with concurrency and checkpoint/resume."""
        chapters_dir = output_dir / "chapters"
        chapters_dir.mkdir(parents=True, exist_ok=True)

        mp3_name = format_chapter_filename(chapter.index, chapter.title, "mp3")
        srt_name = format_chapter_filename(chapter.index, chapter.title, "srt")
        mp3_path = chapters_dir / mp3_name
        srt_path = chapters_dir / srt_name

        # Resume / checkpoint check
        if (
            self.export_config.resume
            and not force
            and mp3_path.exists()
            and mp3_path.stat().st_size > 1024
            and (not self.export_config.export_srt or srt_path.exists())
        ):
            from audiobook_generator.audio.ffmpeg_utils import probe_duration_ms

            dur = await probe_duration_ms(mp3_path)
            return ChapterStatus(
                chapter_index=chapter.index,
                title=chapter.title,
                status="skipped",
                duration_ms=dur,
                mp3_file=str(mp3_path),
                srt_file=str(srt_path) if srt_path.exists() else None,
            )

        # Build or use supplied ChapterScript
        default_provider = self._get_provider()
        if chapter_script is None:
            if self.mode == GenerationMode.DRAMA:
                chapter_script = await direct_chapter(chapter, self.cast_manager, self.llm_config)
            else:
                chapter_script = build_narrator_script(
                    chapter, max_chunk_chars=default_provider.max_chunk_chars()
                )

        # Expand any overly long script lines to respect provider chunk limit
        expanded_lines: list[ScriptLine] = []
        for line in chapter_script.lines:
            profile = self.cast_registry.characters.get(line.speaker)
            prov = self._get_provider(profile.provider if profile and profile.provider else None)
            max_len = prov.max_chunk_chars()
            if len(line.text) <= max_len:
                expanded_lines.append(line)
            else:
                sub_chunks = smart_chunk_text(line.text, max_chars=max_len)
                for idx_c, sc in enumerate(sub_chunks):
                    expanded_lines.append(
                        line.model_copy(
                            update={
                                "id": f"{line.id}_p{idx_c+1}",
                                "text": sc,
                                "pause_after_ms": line.pause_after_ms if idx_c == len(sub_chunks) - 1 else 180,
                            }
                        )
                    )

        total_lines = len(expanded_lines)
        if total_lines == 0:
            return ChapterStatus(
                chapter_index=chapter.index,
                title=chapter.title,
                status="skipped",
                error="Empty chapter content",
            )

        sem = asyncio.Semaphore(self.export_config.concurrency)
        done_count = 0
        done_lock = asyncio.Lock()

        with tempfile.TemporaryDirectory(prefix=f"ab_ch{chapter.index}_") as tmp_str:
            tmp_dir = Path(tmp_str)
            wav_results: list[tuple[int, Path, int, ScriptLine]] = []

            async def process_line(order: int, line: ScriptLine) -> tuple[int, Path, int, ScriptLine]:
                nonlocal done_count
                profile = self.cast_registry.characters.get(line.speaker)
                if profile is None:
                    profile = self.cast_manager.register_character(line.speaker, increment_lines=0)

                provider_id = profile.provider if (self.mode == GenerationMode.DRAMA and profile.provider) else self.tts_config.provider
                provider = self._get_provider(provider_id)
                voice_id = (
                    profile.voice
                    if (self.mode == GenerationMode.DRAMA and profile.voice)
                    else self.tts_config.voice
                )
                speed = max(0.5, min(2.0, self.tts_config.speed * (profile.speed if self.mode == GenerationMode.DRAMA else 1.0)))
                pitch = max(-20, min(20, self.tts_config.pitch + (profile.pitch if self.mode == GenerationMode.DRAMA else 0)))

                req = SynthesisRequest(
                    text=line.text,
                    voice=voice_id,
                    model=self.tts_config.model,
                    speed=speed,
                    volume=self.tts_config.volume,
                    pitch=pitch,
                    emotion=line.emotion,
                    instruction=line.instruction,
                    extra=self.tts_config.extra,
                )

                async with sem:
                    audio_bytes, fmt = await self._synthesize_with_retry(provider, req)

                raw_path = tmp_dir / f"raw_{order:04d}.{fmt}"
                wav_path = tmp_dir / f"seg_{order:04d}.wav"
                raw_path.write_bytes(audio_bytes)
                dur_ms = await normalize_to_wav(raw_path, wav_path)

                async with done_lock:
                    done_count += 1
                    if on_line_done:
                        on_line_done(done_count, total_lines)

                return (order, wav_path, dur_ms, line)

            tasks = [process_line(i, line) for i, line in enumerate(expanded_lines)]
            wav_results = sorted(await asyncio.gather(*tasks), key=lambda x: x[0])

            # Assemble WAV sequence with smart pauses & compute exact SRT timestamps
            final_wavs: list[Path] = []
            srt_entries: list[SubtitleEntry] = []
            silence_cache: dict[int, Path] = {}
            cursor_ms = 0

            for idx_w, (_, wav_path, dur_ms, line) in enumerate(wav_results):
                final_wavs.append(wav_path)
                srt_entries.append(
                    SubtitleEntry(
                        index=idx_w + 1,
                        start_ms=cursor_ms,
                        end_ms=cursor_ms + dur_ms,
                        speaker=line.speaker,
                        text=line.text,
                    )
                )
                cursor_ms += dur_ms

                # Determine natural pause after this line
                if idx_w + 1 < len(wav_results):
                    next_line = wav_results[idx_w + 1][3]
                    if idx_w == 0 and line.text == chapter.title.strip():
                        pause_ms = self.export_config.chapter_title_pause_ms
                    elif line.speaker != next_line.speaker:
                        pause_ms = self.export_config.speaker_change_pause_ms
                    else:
                        pause_ms = line.pause_after_ms or self.export_config.line_pause_ms

                    if pause_ms >= 50:
                        if pause_ms not in silence_cache:
                            sil_path = tmp_dir / f"silence_{pause_ms}.wav"
                            await generate_silence_wav(pause_ms, sil_path)
                            silence_cache[pause_ms] = sil_path
                        final_wavs.append(silence_cache[pause_ms])
                        cursor_ms += pause_ms

            total_dur_ms = await concat_wavs_to_mp3(
                final_wavs,
                mp3_path,
                bitrate=self.export_config.bitrate,
                normalize_audio=self.export_config.normalize_audio,
            )
            tag_mp3(mp3_path, chapter.index, chapter.title, self.metadata)

            srt_out: str | None = None
            if self.export_config.export_srt:
                write_srt(
                    srt_entries,
                    srt_path,
                    include_speaker=(self.mode == GenerationMode.DRAMA),
                )
                srt_out = str(srt_path)

        return ChapterStatus(
            chapter_index=chapter.index,
            title=chapter.title,
            status="completed",
            lines_total=total_lines,
            lines_done=total_lines,
            duration_ms=total_dur_ms,
            mp3_file=str(mp3_path),
            srt_file=srt_out,
        )

    async def run(
        self,
        chapters: list[Chapter],
        output_dir: Path,
        scripts: dict[int, ChapterScript] | None = None,
        force_chapters: set[int] | None = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> PipelineProgress:
        """Synthesize selected chapters and export MP3, M4B audiobook, SRT subtitles, and ZIP bundle."""
        enabled_chapters = [c for c in chapters if c.enabled]
        progress = PipelineProgress(
            status="running",
            total_chapters=len(enabled_chapters),
            completed_chapters=0,
            message="Initializing synthesis pipeline...",
            chapters=[
                ChapterStatus(chapter_index=c.index, title=c.title, status="pending")
                for c in enabled_chapters
            ],
        )
        if on_progress:
            on_progress(progress)

        output_dir.mkdir(parents=True, exist_ok=True)
        chapter_tracks: list[tuple[int, str, Path]] = []

        for idx_pos, chapter in enumerate(enabled_chapters):
            progress.current_chapter = chapter.title
            progress.chapters[idx_pos].status = "running"
            progress.message = f"正在合成 ({idx_pos + 1}/{len(enabled_chapters)}): {chapter.title}"
            if on_progress:
                on_progress(progress)

            def _line_cb(done: int, total: int, pos: int = idx_pos) -> None:
                progress.chapters[pos].lines_done = done
                progress.chapters[pos].lines_total = total
                if on_progress:
                    on_progress(progress)

            try:
                status = await self.synthesize_chapter(
                    chapter=chapter,
                    output_dir=output_dir,
                    chapter_script=(scripts or {}).get(chapter.index),
                    force=bool(force_chapters and chapter.index in force_chapters),
                    on_line_done=_line_cb,
                )
                progress.chapters[idx_pos] = status
                if status.mp3_file and Path(status.mp3_file).exists():
                    chapter_tracks.append((chapter.index, chapter.title, Path(status.mp3_file)))
                progress.completed_chapters += 1
            except Exception as exc:
                progress.chapters[idx_pos].status = "failed"
                progress.chapters[idx_pos].error = str(exc)
                progress.message = f"章节 {chapter.title} 合成失败: {exc}"
            if on_progress:
                on_progress(progress)

        # Export M4B audiobook if requested and at least one chapter succeeded
        if self.export_config.export_m4b and chapter_tracks:
            progress.message = "正在封装带章节书签的 M4B 有声书..."
            if on_progress:
                on_progress(progress)
            m4b_name = f"{sanitize_filename(self.metadata.title)}.m4b"
            m4b_path = output_dir / m4b_name
            await export_m4b_audiobook(chapter_tracks, m4b_path, self.metadata)
            progress.m4b_file = str(m4b_path)

        # Create downloadable ZIP archive
        if chapter_tracks:
            zip_name = f"{sanitize_filename(self.metadata.title)}_audiobook.zip"
            zip_path = output_dir / zip_name
            create_export_zip(output_dir, zip_path)
            progress.zip_file = str(zip_path)

        any_failed = any(c.status == "failed" for c in progress.chapters)
        progress.status = "completed" if not any_failed else ("completed" if chapter_tracks else "failed")
        progress.current_chapter = ""
        progress.message = (
            f"全部完成！共输出 {len(chapter_tracks)} 个章节音频。"
            if not any_failed
            else f"合成结束：{len(chapter_tracks)} 章成功，部分章节失败，可重试单章。"
        )
        if on_progress:
            on_progress(progress)
        return progress
