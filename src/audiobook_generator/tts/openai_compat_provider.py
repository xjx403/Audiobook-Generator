"""Unified OpenAI-Compatible `/v1/audio/speech` adapter.

Works seamlessly with:
- OpenAI Audio API (`gpt-4o-mini-tts` / `tts-1-hd` — note: OpenAI legacy TTS deprecation Jan 2027)
- SiliconFlow 硅基流动 (`FunAudioLLM/CosyVoice2-0.5B`, `fishaudio/fish-speech-1.5`, `IndexTeam/IndexTTS-2`)
- Self-hosted Open-Source TTS Servers (Kokoro-FastAPI, Qwen3-TTS via vLLM-Omni, CosyVoice 3,
  IndexTTS-2, Chatterbox, Fish-Speech S2-Pro, Orpheus TTS, OpenedAI-Speech)
"""

from __future__ import annotations

import os

import httpx

from audiobook_generator.config import Emotion
from audiobook_generator.tts.base import (
    BaseTTSProvider,
    ProviderMeta,
    SynthesisRequest,
    SynthesisResult,
    TTSProviderError,
    VoiceInfo,
)

_EMOTION_INSTRUCTIONS: dict[Emotion, str] = {
    Emotion.NEUTRAL: "Speak clearly and naturally like a professional audiobook narrator.",
    Emotion.HAPPY: "Speak warmly with a joyful, smiling tone.",
    Emotion.EXCITED: "Speak energetically with heightened excitement and momentum.",
    Emotion.SAD: "Speak softly and slowly with melancholic sadness.",
    Emotion.ANGRY: "Speak firmly with tense, forceful anger.",
    Emotion.FEARFUL: "Speak nervously with breathy tension and fear.",
    Emotion.SURPRISED: "Speak with sudden astonishment and raised inflection.",
    Emotion.WHISPER: "Speak in a hushed, intimate whisper.",
    Emotion.TENDER: "Speak gently with warmth and affection.",
    Emotion.SERIOUS: "Speak with grave, steady authority.",
    Emotion.SARCASTIC: "Speak with dry, ironic sarcasm.",
}


class OpenAICompatibleTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="openai_compat",
        name="OpenAI 兼容接口 (硅基流动 / 本地开源 Kokoro·CosyVoice·Qwen3·IndexTTS2)",
        category="open_source_compat",
        tier="S",
        default_model="gpt-4o-mini-tts",
        recommended_models=[
            "FunAudioLLM/CosyVoice2-0.5B",
            "fishaudio/fish-speech-1.5",
            "IndexTeam/IndexTTS-2",
            "kokoro",
            "qwen3-tts",
            "gpt-4o-mini-tts",
        ],
        pricing_summary="本地开源部署 $0（仅电费/显卡）；硅基流动等云端托管低至 ¥5~¥15/百万字符",
        zh_quality="4.8/5 取决于后端（CosyVoice3/Qwen3-TTS/IndexTTS2 顶级）",
        en_quality="4.9/5 取决于后端（Kokoro-82M/Chatterbox/Orpheus 极佳）",
        supports_emotion=True,
        supports_cloning=True,
        supports_multi_dialect=True,
        max_chars_per_request=2000,
        requires_api_key=False,
        env_vars=["OPENAI_TTS_API_KEY", "OPENAI_TTS_BASE_URL", "OPENAI_TTS_MODEL"],
        default_base_url="https://api.openai.com/v1",
        docs_url="https://docs.siliconflow.cn/api-reference/audio/create-speech",
        best_for="一键对接硅基流动（CosyVoice2/IndexTTS2）或本地 GPU 开源模型（Kokoro-FastAPI / vLLM-Omni / Chatterbox），实现零边际成本大规模生产",
        notes="修改 base_url 即可无缝切换任何兼容 `/v1/audio/speech` 的云端或本地服务。注：OpenAI 官方旧版 tts-1/gpt-4o-mini-tts 计划于 2027-01-06 停服迁移至 Realtime 系列，强烈推荐接入硅基流动或本地开源服务。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="alloy", name="Alloy (通用中性 / 兼容默认)", gender="neutral", language="zh-CN", role_hint="narrator", description="标准通用音色"),
            VoiceInfo(id="onyx", name="Onyx (低沉男旁白)", gender="male", language="en-US", role_hint="narrator", description="Deep narrator male"),
            VoiceInfo(id="nova", name="Nova (明亮女声)", gender="female", language="en-US", role_hint="young_female", description="Bright expressive female"),
            VoiceInfo(id="echo", name="Echo (青年男声)", gender="male", language="en-US", role_hint="young_male", description="Balanced young male"),
            VoiceInfo(id="shimmer", name="Shimmer (柔和女声)", gender="female", language="en-US", role_hint="mature_female", description="Warm gentle female"),
            VoiceInfo(id="sage", name="Sage (知性沉稳)", gender="female", language="en-US", role_hint="elder", description="Composed mature voice"),
            VoiceInfo(id="FunAudioLLM/CosyVoice2-0.5B:alex", name="硅基流动 CosyVoice2 - Alex (沉稳男)", gender="male", language="zh-CN", role_hint="narrator", description="硅基流动托管 CosyVoice2 男声"),
            VoiceInfo(id="FunAudioLLM/CosyVoice2-0.5B:anna", name="硅基流动 CosyVoice2 - Anna (沉稳女)", gender="female", language="zh-CN", role_hint="mature_female", description="硅基流动托管 CosyVoice2 女声"),
            VoiceInfo(id="FunAudioLLM/CosyVoice2-0.5B:bella", name="硅基流动 CosyVoice2 - Bella (少女音)", gender="female", language="zh-CN", role_hint="young_female", description="硅基流动托管 CosyVoice2 少女"),
            VoiceInfo(id="FunAudioLLM/CosyVoice2-0.5B:charles", name="硅基流动 CosyVoice2 - Charles (磁性男)", gender="male", language="zh-CN", role_hint="mature_male", description="硅基流动托管 CosyVoice2 磁性男声"),
            VoiceInfo(id="zm_yunjian", name="Kokoro-FastAPI 中文男声 (zm_yunjian)", gender="male", language="zh-CN", role_hint="narrator", description="本地 Kokoro-82M 中文男声"),
            VoiceInfo(id="zf_xiaoxiao", name="Kokoro-FastAPI 中文女声 (zf_xiaoxiao)", gender="female", language="zh-CN", role_hint="young_female", description="本地 Kokoro-82M 中文女声"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        base_url = (
            self.config.base_url
            or os.getenv("OPENAI_TTS_BASE_URL")
            or self.META.default_base_url
        ).rstrip("/")
        api_key = self.config.api_key or os.getenv("OPENAI_TTS_API_KEY") or "local-no-key"
        model = request.model or self.config.model or os.getenv("OPENAI_TTS_MODEL") or self.META.default_model

        if "api.openai.com" in base_url and api_key == "local-no-key":
            raise TTSProviderError(
                "OpenAI TTS requires `OPENAI_TTS_API_KEY` (or change base_url to a local server like http://localhost:8880/v1)."
            )

        payload: dict[str, object] = {
            "model": model,
            "voice": request.voice,
            "input": request.text,
            "response_format": "mp3",
            "speed": max(0.25, min(2.0, request.speed)),
        }

        instruction = request.instruction or (
            _EMOTION_INSTRUCTIONS.get(request.emotion) if request.emotion != Emotion.NEUTRAL else None
        )
        if instruction and ("gpt-4o" in model or "qwen" in model.lower() or "cosyvoice" in model.lower()):
            payload["instructions"] = instruction

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        endpoint = base_url if base_url.endswith("/audio/speech") else f"{base_url}/audio/speech"
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(endpoint, json=payload, headers=headers)
            if resp.status_code >= 400:
                raise TTSProviderError(f"OpenAI-Compat TTS HTTP {resp.status_code}: {resp.text[:300]}")
            audio = resp.content

        if not audio:
            raise TTSProviderError("OpenAI-Compatible TTS returned empty audio.")
        fmt = "wav" if audio[:4] == b"RIFF" else "mp3"
        return SynthesisResult(
            audio_bytes=audio,
            audio_format=fmt,
            provider=self.META.id,
            voice=request.voice,
        )
