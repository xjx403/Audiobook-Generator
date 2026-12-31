"""Central TTS provider registry and 2026 market catalog (Cloud APIs + Open-Source Self-Hosted)."""

from __future__ import annotations

import os
from typing import Type

from pydantic import BaseModel

from audiobook_generator.config import TTSConfig
from audiobook_generator.tts.azure_provider import AzureSpeechTTSProvider
from audiobook_generator.tts.base import BaseTTSProvider, ProviderMeta, VoiceInfo
from audiobook_generator.tts.cartesia_provider import CartesiaTTSProvider
from audiobook_generator.tts.dashscope_provider import DashScopeQwenTTSProvider
from audiobook_generator.tts.edge_provider import EdgeTTSProvider
from audiobook_generator.tts.elevenlabs_provider import ElevenLabsTTSProvider
from audiobook_generator.tts.fish_provider import FishAudioTTSProvider
from audiobook_generator.tts.google_provider import GoogleCloudTTSProvider
from audiobook_generator.tts.minimax_provider import MiniMaxTTSProvider
from audiobook_generator.tts.openai_compat_provider import OpenAICompatibleTTSProvider
from audiobook_generator.tts.volcengine_provider import VolcengineDoubaoTTSProvider


class OpenSourceModelEntry(BaseModel):
    """Metadata for top self-hostable open-weight TTS engines (usable via `openai_compat`)."""

    name: str
    license: str
    languages: str
    vram_hint: str
    cloning: bool
    emotion: bool
    strength: str
    repo_url: str


PROVIDER_CLASSES: dict[str, Type[BaseTTSProvider]] = {
    "edge": EdgeTTSProvider,
    "minimax": MiniMaxTTSProvider,
    "fish_audio": FishAudioTTSProvider,
    "volcengine": VolcengineDoubaoTTSProvider,
    "qwen_tts": DashScopeQwenTTSProvider,
    "elevenlabs": ElevenLabsTTSProvider,
    "cartesia": CartesiaTTSProvider,
    "azure": AzureSpeechTTSProvider,
    "google_cloud": GoogleCloudTTSProvider,
    "openai_compat": OpenAICompatibleTTSProvider,
}

OPEN_SOURCE_TTS_CATALOG: list[OpenSourceModelEntry] = [
    OpenSourceModelEntry(
        name="Qwen3-TTS (0.6B / 1.7B)",
        license="Apache 2.0 (可商用)",
        languages="中/英/日/韩等 10+ 语种及方言",
        vram_hint="4~8 GB VRAM",
        cloning=True,
        emotion=True,
        strength="3 秒零样本克隆 + 自然语言描述造音色（Voice Design），支持 vLLM-Omni 托管",
        repo_url="https://github.com/QwenLM/Qwen3-TTS",
    ),
    OpenSourceModelEntry(
        name="CosyVoice 3 (FunAudioLLM)",
        license="Apache 2.0 (可商用)",
        languages="中文/方言/英/日/韩跨语种",
        vram_hint="6~8 GB VRAM",
        cloning=True,
        emotion=True,
        strength="中文方言与细粒度情绪/笑声/语气控制极强，硅基流动也提供云端免部署调用",
        repo_url="https://github.com/FunAudioLLM/CosyVoice",
    ),
    OpenSourceModelEntry(
        name="IndexTTS-2 (B站开源)",
        license="Apache 2.0 (可商用)",
        languages="中/英",
        vram_hint="6~8 GB VRAM",
        cloning=True,
        emotion=True,
        strength="专为影视配音与有声书设计，支持音色与情绪解耦控制及精确时长对齐",
        repo_url="https://github.com/index-tts/index-tts",
    ),
    OpenSourceModelEntry(
        name="Fish Audio S2-Pro / Drama 3",
        license="Open Weights (见官方协议)",
        languages="68+ 语种",
        vram_hint="8~16 GB VRAM",
        cloning=True,
        emotion=True,
        strength="多角色戏剧演绎与中英混读准确度顶尖，云端还提供免费额度",
        repo_url="https://github.com/fishaudio/fish-speech",
    ),
    OpenSourceModelEntry(
        name="Kokoro-82M (Kokoro-FastAPI)",
        license="Apache 2.0 (可商用)",
        languages="英/中/日/法/西等",
        vram_hint="CPU 可跑 / 1~2 GB VRAM",
        cloning=False,
        emotion=False,
        strength="仅 82M 参数极速轻量，CPU 也能实时生成，自带 OpenAI 兼容 Docker 镜像",
        repo_url="https://github.com/remsky/Kokoro-FastAPI",
    ),
    OpenSourceModelEntry(
        name="Chatterbox (Resemble AI)",
        license="MIT (可商用)",
        languages="23 语种",
        vram_hint="4~6 GB VRAM",
        cloning=True,
        emotion=True,
        strength="MIT 协议可自由商用，支持情感夸张度调节与高质量零样本克隆",
        repo_url="https://github.com/resemble-ai/chatterbox",
    ),
    OpenSourceModelEntry(
        name="Orpheus TTS / Dia2",
        license="Apache 2.0 (可商用)",
        languages="英语对话与叙事",
        vram_hint="8~12 GB VRAM",
        cloning=True,
        emotion=True,
        strength="原生支持双人对话、笑声/停顿等副语言标签，英文播客与有声剧极佳",
        repo_url="https://github.com/canopyai/Orpheus-TTS",
    ),
]


def get_provider_class(provider_id: str) -> Type[BaseTTSProvider]:
    cls = PROVIDER_CLASSES.get(provider_id)
    if cls is None:
        valid = ", ".join(PROVIDER_CLASSES.keys())
        raise ValueError(f"Unknown TTS provider '{provider_id}'. Valid providers: {valid}")
    return cls


def create_provider(config: TTSConfig) -> BaseTTSProvider:
    cls = get_provider_class(config.provider)
    return cls(config)


def is_provider_configured(meta: ProviderMeta) -> bool:
    if not meta.requires_api_key:
        return True
    if not meta.env_vars:
        return True
    # Primary key is always first env var (plus second for volcengine)
    if meta.id == "volcengine":
        return bool(os.getenv("VOLCENGINE_APP_ID") and os.getenv("VOLCENGINE_ACCESS_TOKEN"))
    return bool(os.getenv(meta.env_vars[0]))


def list_provider_catalog() -> list[dict]:
    """Return full serialized provider metadata + preset voices + env configuration status."""
    items: list[dict] = []
    for pid, cls in PROVIDER_CLASSES.items():
        meta = cls.get_meta()
        items.append(
            {
                **meta.model_dump(),
                "configured": is_provider_configured(meta),
                "preset_voices": [v.model_dump() for v in cls.preset_voices()],
            }
        )
    return items


def get_preset_voices(provider_id: str) -> list[VoiceInfo]:
    return get_provider_class(provider_id).preset_voices()
