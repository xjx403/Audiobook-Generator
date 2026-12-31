"""Export utilities: ID3-tagged MP3, chapter-indexed M4B audiobook, synchronized SRT subtitles, and ZIP bundles."""

from __future__ import annotations

import zipfile
from pathlib import Path

from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3NoHeaderError
from pydantic import BaseModel

from audiobook_generator.audio.ffmpeg_utils import probe_duration_ms, run_ffmpeg
from audiobook_generator.config import BookMetadata


class SubtitleEntry(BaseModel):
    index: int
    start_ms: int
    end_ms: int
    speaker: str = ""
    text: str


def _format_srt_timestamp(ms: int) -> str:
    ms = max(0, ms)
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def write_srt(entries: list[SubtitleEntry], output_path: Path, include_speaker: bool = False) -> Path:
    """Write a synchronized SubRip (.srt) file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    blocks: list[str] = []
    for i, entry in enumerate(entries, start=1):
        start_ts = _format_srt_timestamp(entry.start_ms)
        end_ts = _format_srt_timestamp(max(entry.end_ms, entry.start_ms + 200))
        prefix = f"[{entry.speaker}] " if (include_speaker and entry.speaker and entry.speaker != "旁白") else ""
        blocks.append(f"{i}\n{start_ts} --> {end_ts}\n{prefix}{entry.text}\n")
    output_path.write_text("\n".join(blocks), encoding="utf-8")
    return output_path


def tag_mp3(mp3_path: Path, chapter_index: int, chapter_title: str, metadata: BookMetadata) -> None:
    """Write standard ID3 metadata tags to an exported chapter MP3."""
    try:
        audio = EasyID3(str(mp3_path))
    except ID3NoHeaderError:
        from mutagen.mp3 import MP3

        mp3 = MP3(str(mp3_path))
        mp3.add_tags()
        mp3.save()
        audio = EasyID3(str(mp3_path))

    audio["title"] = chapter_title
    audio["album"] = metadata.title
    audio["artist"] = metadata.author
    audio["tracknumber"] = str(chapter_index)
    audio["genre"] = "Audiobook"
    audio.save()


def _escape_ffmeta(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("=", "\\=")
        .replace(";", "\\;")
        .replace("#", "\\#")
        .replace("\n", " ")
    )


async def export_m4b_audiobook(
    chapter_tracks: list[tuple[int, str, Path]],
    output_m4b: Path,
    metadata: BookMetadata,
    bitrate: str = "96k",
) -> Path:
    """Package chapter audio files into a single chapter-indexed `.m4b` audiobook with metadata & optional cover."""
    if not chapter_tracks:
        raise ValueError("No chapter audio files available to package into M4B.")

    output_m4b.parent.mkdir(parents=True, exist_ok=True)
    concat_file = output_m4b.with_suffix(".m4b.concat.txt")
    meta_file = output_m4b.with_suffix(".ffmetadata.txt")

    concat_lines: list[str] = []
    meta_lines: list[str] = [
        ";FFMETADATA1",
        f"title={_escape_ffmeta(metadata.title)}",
        f"artist={_escape_ffmeta(metadata.author)}",
        f"album={_escape_ffmeta(metadata.title)}",
        "genre=Audiobook",
        "",
    ]

    cursor_ms = 0
    for _, ch_title, ch_path in chapter_tracks:
        dur_ms = await probe_duration_ms(ch_path)
        escaped_path = str(ch_path.resolve()).replace("'", "'\\''")
        concat_lines.append(f"file '{escaped_path}'")

        end_ms = cursor_ms + max(dur_ms, 100)
        meta_lines.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={cursor_ms}",
                f"END={end_ms}",
                f"title={_escape_ffmeta(ch_title)}",
                "",
            ]
        )
        cursor_ms = end_ms

    concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    meta_file.write_text("\n".join(meta_lines), encoding="utf-8")

    try:
        args = [
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
            "-i",
            str(meta_file),
        ]
        cover_valid = bool(metadata.cover_path and Path(metadata.cover_path).exists())
        if cover_valid:
            args.extend(["-i", str(metadata.cover_path)])

        args.extend(["-map", "0:a", "-map_metadata", "1", "-map_chapters", "1"])
        if cover_valid:
            args.extend(["-map", "2:v", "-c:v", "mjpeg", "-disposition:v:0", "attached_pic"])

        args.extend(
            [
                "-c:a",
                "aac",
                "-b:a",
                bitrate,
                "-movflags",
                "+faststart",
                "-f",
                "ipod",
                str(output_m4b),
            ]
        )
        await run_ffmpeg(args)
        return output_m4b
    finally:
        concat_file.unlink(missing_ok=True)
        meta_file.unlink(missing_ok=True)


def create_export_zip(output_dir: Path, zip_path: Path) -> Path:
    """Create a downloadable ZIP archive containing MP3 chapters, SRT subtitles, and M4B audiobook."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    allowed_exts = {".mp3", ".m4b", ".srt", ".json"}
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(output_dir.rglob("*")):
            if file_path.is_file() and file_path.suffix.lower() in allowed_exts and file_path != zip_path:
                zf.write(file_path, arcname=file_path.relative_to(output_dir))
    return zip_path
