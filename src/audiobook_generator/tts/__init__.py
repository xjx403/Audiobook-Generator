"""Pluggable TTS provider registry and adapters."""

from .base import (
    BaseTTSProvider,
    ProviderMeta,
    SynthesisRequest,
    SynthesisResult,
    TTSProviderError,
    VoiceInfo,
)
from .registry import (
    OPEN_SOURCE_TTS_CATALOG,
    PROVIDER_CLASSES,
    create_provider,
    get_preset_voices,
    get_provider_class,
    list_provider_catalog,
)

__all__ = [
    "BaseTTSProvider",
    "ProviderMeta",
    "SynthesisRequest",
    "SynthesisResult",
    "TTSProviderError",
    "VoiceInfo",
    "OPEN_SOURCE_TTS_CATALOG",
    "PROVIDER_CLASSES",
    "create_provider",
    "get_preset_voices",
    "get_provider_class",
    "list_provider_catalog",
]
