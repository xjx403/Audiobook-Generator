"""Base interfaces and data structures for pluggable TTS engines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from audiobook_generator.config import Emotion, TTSConfig


class VoiceInfo(BaseModel):
    """Describes an individual voice exposed by a TTS provider."""

    id: str
    name: str
    gender: str = "neutral"  # male | female | neutral
    language: str = "zh-CN"
    role_hint: str = "general"  # narrator | young_male | young_female | mature_male | mature_female | elder
    description: str = ""
    style_tags: list[str] = Field(default_factory=list)


class ProviderMeta(BaseModel):
    """Rich metadata powering the CLI/Web TTS comparison catalog and config forms."""

    id: str
    name: str
    category: str  # free | commercial_global | commercial_cn | open_source_compat
    tier: str  # S+ | S | A | Free
    default_model: str
    recommended_models: list[str] = Field(default_factory=list)
    pricing_summary: str
    zh_quality: str  # e.g. "5/5 顶级中文情感"
    en_quality: str
    supports_emotion: bool = False
    supports_cloning: bool = False
    supports_multi_dialect: bool = False
    max_chars_per_request: int = 500
    requires_api_key: bool = True
    env_vars: list[str] = Field(default_factory=list)
    default_base_url: str = ""
    docs_url: str = ""
    best_for: str = ""
    notes: str = ""


class SynthesisRequest(BaseModel):
    """Normalized TTS synthesis input passed to any provider."""

    text: str
    voice: str
    model: str | None = None
    speed: float = 1.0
    volume: float = 1.0
    pitch: int = 0
    emotion: Emotion = Emotion.NEUTRAL
    instruction: str | None = None
    output_format: str = "mp3"
    extra: dict[str, Any] = Field(default_factory=dict)


class SynthesisResult(BaseModel):
    """Synthesized audio payload returned by a TTS provider."""

    audio_bytes: bytes
    audio_format: str = "mp3"
    provider: str
    voice: str


class TTSProviderError(RuntimeError):
    """Raised when a TTS provider fails to synthesize audio."""


class BaseTTSProvider(ABC):
    """Abstract base class implemented by every TTS provider adapter."""

    META: ProviderMeta

    def __init__(self, config: TTSConfig) -> None:
        self.config = config

    @classmethod
    def get_meta(cls) -> ProviderMeta:
        return cls.META

    @classmethod
    @abstractmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        """Curated default voices used for UI selection & Stage 3 auto-casting."""

    async def list_voices(self) -> list[VoiceInfo]:
        """Return available voices (providers may override to query live APIs)."""
        return self.preset_voices()

    @abstractmethod
    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        """Synthesize a text chunk into audio bytes (MP3 or WAV)."""

    def max_chunk_chars(self) -> int:
        return self.META.max_chars_per_request

    def _require_key(self, env_var: str, explicit: str | None = None) -> str:
        import os

        key = explicit or self.config.api_key or os.getenv(env_var)
        if not key:
            raise TTSProviderError(
                f"{self.META.name} requires an API key. Set `{env_var}` in .env or provide it in settings."
            )
        return key
