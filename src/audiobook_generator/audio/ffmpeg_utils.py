"""Cross-platform FFmpeg / FFprobe utilities for audio normalization, silence, and lossless stitching."""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path


class FFmpegError(RuntimeError):
    """Raised when ffmpeg or ffprobe is unavailable or exits non-zero."""


def find_ffmpeg() -> str:
    """Locate ffmpeg executable from FFMPEG_PATH env or system PATH."""
    explicit = os.getenv("FFMPEG_PATH")
    if explicit and Path(explicit).exists():
        return explicit
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FFmpegError(
        "ffmpeg not found on PATH. Install ffmpeg (e.g. `apt install ffmpeg` or `brew install ffmpeg`) "
        "or set FFMPEG_PATH in .env."
    )


def find_ffprobe() -> str:
    explicit = os.getenv("FFPROBE_PATH")
    if explicit and Path(explicit).exists():
        return explicit
    found = shutil.which("ffprobe")
    if found:
        return found
    # Try sibling of FFMPEG_PATH
    ffmpeg_path = os.getenv("FFMPEG_PATH")
    if ffmpeg_path:
        sibling = Path(ffmpeg_path).with_name("ffprobe" + Path(ffmpeg_path).suffix)
        if sibling.exists():
            return str(sibling)
    raise FFmpegError("ffprobe not found on PATH.")


async def run_ffmpeg(args: list[str]) -> tuple[bytes, bytes]:
    ffmpeg = find_ffmpeg()
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise FFmpegError(f"ffmpeg failed ({proc.returncode}): {stderr.decode('utf-8', errors='replace').strip()}")
    return stdout, stderr


async def probe_duration_ms(audio_path: Path) -> int:
    """Return exact audio duration in milliseconds via ffprobe (with mutagen fallback)."""
    try:
        ffprobe = find_ffprobe()
        proc = await asyncio.create_subprocess_exec(
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
        if proc.returncode == 0:
            raw = stdout.decode().strip()
            if raw:
                return max(0, int(round(float(raw) * 1000)))
    except Exception:
        pass

    try:
        from mutagen import File as MutagenFile

        mf = MutagenFile(str(audio_path))
        if mf is not None and mf.info is not None:
            return max(0, int(round(mf.info.length * 1000)))
    except Exception:
        pass
    return 0


async def normalize_to_wav(src_path: Path, dst_wav: Path, sample_rate: int = 44100) -> int:
    """Convert any provider's MP3/WAV/Opus clip into uniform 44.1kHz stereo PCM WAV and return duration ms."""
    await run_ffmpeg(
        [
            "-y",
            "-i",
            str(src_path),
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(dst_wav),
        ]
    )
    return await probe_duration_ms(dst_wav)


async def generate_silence_wav(duration_ms: int, dst_wav: Path, sample_rate: int = 44100) -> None:
    """Generate an exact-duration silent PCM WAV clip for natural pacing between lines."""
    secs = max(0.05, duration_ms / 1000.0)
    await run_ffmpeg(
        [
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={sample_rate}:cl=mono",
            "-t",
            f"{secs:.3f}",
            "-c:a",
            "pcm_s16le",
            str(dst_wav),
        ]
    )


def _escape_concat_path(path: Path) -> str:
    return str(path.resolve()).replace("'", "'\\''")


async def concat_wavs_to_mp3(
    wav_files: list[Path],
    output_mp3: Path,
    bitrate: str = "128k",
    normalize_audio: bool = False,
) -> int:
    """Concatenate uniform WAV clips and encode to MP3, returning total duration in ms."""
    if not wav_files:
        raise FFmpegError("No WAV files provided to concatenate.")

    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    concat_list = output_mp3.with_suffix(".concat.txt")
    lines = [f"file '{_escape_concat_path(p)}'" for p in wav_files]
    concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        args = [
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
        ]
        if normalize_audio:
            args.extend(["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"])
        args.extend(
            [
                "-c:a",
                "libmp3lame",
                "-b:a",
                bitrate,
                "-ar",
                "44100",
                str(output_mp3),
            ]
        )
        await run_ffmpeg(args)
        return await probe_duration_ms(output_mp3)
    finally:
        concat_list.unlink(missing_ok=True)
