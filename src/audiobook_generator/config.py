"""Application configuration and domain models."""

from __future__ import annotations

import os
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class Emotion(str, Enum):
    """Normalized emotions mapped to provider-specific delivery instructions/styles."""

    NEUTRAL = "neutral"
    HAPPY = "happy"
    SAD = "sad"
    ANGRY = "angry"
    FEARFUL = "fearful"
    SURPRISED = "surprised"
    WHISPER = "whisper"
    EXCITED = "excited"
    TENDER = "tender"
    SERIOUS = "serious"
    SARCASTIC = "sarcastic"


class GenerationMode(str, Enum):
    """Single-narrator audiobook vs Stage 3 multi-character audio drama."""

    NARRATOR = "narrator"
    DRAMA = "drama"


class TTSConfig(BaseModel):
    """Configuration for a TTS synthesis request or project default."""

    provider: str = Field(default="edge", description="TTS provider ID from registry")
    model: str | None = Field(default=None, description="Provider model ID (optional)")
    voice: str = Field(default="zh-CN-YunyangNeural", description="Default narrator voice ID")
    speed: float = Field(default=1.0, ge=0.5, le=2.0, description="Speaking speed multiplier")
    volume: float = Field(default=1.0, ge=0.2, le=2.0, description="Volume multiplier")
    pitch: int = Field(default=0, ge=-20, le=20, description="Pitch shift in semitones/Hz percent")
    api_key: str | None = Field(default=None, description="Explicit API key override")
    base_url: str | None = Field(default=None, description="Explicit API base URL override")
    extra: dict[str, Any] = Field(default_factory=dict, description="Provider-specific options")


class LLMConfig(BaseModel):
    """Configuration for Stage 3 LLM Drama Director (OpenAI-compatible API)."""

    enabled: bool = Field(default=False, description="Use LLM instead of local heuristic splitter")
    api_key: str | None = Field(default=None)
    base_url: str = Field(default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1"))
    model: str = Field(default_factory=lambda: os.getenv("LLM_MODEL", "deepseek-chat"))
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    max_chunk_chars: int = Field(default=2200, ge=400, le=8000)

    def resolved_api_key(self) -> str | None:
        return self.api_key or os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")


class ExportConfig(BaseModel):
    """Audio mastering & export options."""

    export_mp3: bool = True
    export_m4b: bool = True
    export_srt: bool = True
    chapter_title_pause_ms: int = Field(default=700, ge=0, le=3000)
    line_pause_ms: int = Field(default=320, ge=0, le=2000)
    speaker_change_pause_ms: int = Field(default=480, ge=0, le=2500)
    normalize_audio: bool = Field(default=False, description="Apply EBU R128 loudness normalization")
    bitrate: str = Field(default="128k")
    concurrency: int = Field(default=3, ge=1, le=12)
    max_retries: int = Field(default=3, ge=1, le=8)
    resume: bool = Field(default=True, description="Skip already generated chapters")


class BookMetadata(BaseModel):
    """Metadata attached to exported MP3/M4B files."""

    title: str = "Untitled Audiobook"
    author: str = "Unknown Author"
    language: str = "zh-CN"
    cover_path: str | None = None


def get_workspace_dir() -> Path:
    """Resolve persistent studio workspace directory."""
    env_dir = os.getenv("AUDIOBOOK_WORKSPACE_DIR")
    base = Path(env_dir) if env_dir else Path.cwd() / "workspace"
    base.mkdir(parents=True, exist_ok=True)
    return base
