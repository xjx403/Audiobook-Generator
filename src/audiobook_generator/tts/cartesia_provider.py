"""Cartesia Sonic 3 / Sonic 3.6 ultra-low-latency TTS adapter."""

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

_CARTESIA_EMOTION: dict[Emotion, str] = {
    Emotion.NEUTRAL: "neutral",
    Emotion.HAPPY: "happy",
    Emotion.EXCITED: "excited",
    Emotion.SAD: "sad",
    Emotion.ANGRY: "angry",
    Emotion.FEARFUL: "scared",
    Emotion.SURPRISED: "surprised",
    Emotion.WHISPER: "calm",
    Emotion.TENDER: "affectionate",
    Emotion.SERIOUS: "serious",
    Emotion.SARCASTIC: "sarcastic",
}


class CartesiaTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="cartesia",
        name="Cartesia Sonic 3.6 / Sonic 3",
        category="commercial_global",
        tier="S",
        default_model="sonic-3",
        recommended_models=["sonic-3.6", "sonic-3.5", "sonic-3"],
        pricing_summary="约 $38~$50 / 100万字符（超低延迟王者，40~90ms 首字延迟）",
        zh_quality="4.4/5 支持中文及 49 语种，语速自然",
        en_quality="4.9/5 极速+自然情感（可笑声/叹气）",
        supports_emotion=True,
        supports_cloning=True,
        supports_multi_dialect=False,
        max_chars_per_request=2000,
        requires_api_key=True,
        env_vars=["CARTESIA_API_KEY", "CARTESIA_VERSION"],
        default_base_url="https://api.cartesia.ai",
        docs_url="https://docs.cartesia.ai/api-reference/tts/bytes",
        best_for="超高速批量生成、实时语音交互 Agent、英文/多语种低成本高质感有声书",
        notes="支持 Sonic-3 / Sonic-3.6 的原生 emotion 控制与速度调节，首包延迟全行业最低。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="a0e99841-438c-4a64-b679-ae501e7d6091", name="Barbershop Man (Warm Narrator)", gender="male", language="en-US", role_hint="narrator", description="Warm storytelling male voice"),
            VoiceInfo(id="79a125e8-cd45-4c13-8a67-188112f4dd22", name="British Lady (Classic Narrator)", gender="female", language="en-GB", role_hint="mature_female", description="Articulate British female narrator"),
            VoiceInfo(id="694f9389-aac1-45b6-b726-9d9369183238", name="Sarah (Soothing Female)", gender="female", language="en-US", role_hint="young_female", description="Natural expressive female"),
            VoiceInfo(id="41534e16-2966-4c6b-9670-111411def906", name="Newsman (Clear Male)", gender="male", language="en-US", role_hint="mature_male", description="Crisp clear male voice"),
            VoiceInfo(id="e90c6678-f0d3-4767-9883-5d0ecf5894a8", name="Chinese Commercial Man (中文男声)", gender="male", language="zh-CN", role_hint="narrator", description="Clear Mandarin male voice"),
            VoiceInfo(id="0b904166-a29f-4d2e-bb20-41ca302f98e9", name="Chinese Female Conversational (中文女声)", gender="female", language="zh-CN", role_hint="young_female", description="Natural Mandarin female voice"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        api_key = self._require_key("CARTESIA_API_KEY")
        base_url = (self.config.base_url or self.META.default_base_url).rstrip("/")
        api_version = os.getenv("CARTESIA_VERSION", "2026-08-14")
        model = request.model or self.config.model or self.META.default_model

        generation_config: dict[str, object] = {
            "speed": max(0.6, min(1.5, request.speed)),
            "volume": max(0.5, min(2.0, request.volume)),
        }
        if request.emotion != Emotion.NEUTRAL:
            generation_config["emotion"] = _CARTESIA_EMOTION.get(request.emotion, "neutral")

        payload = {
            "model_id": model,
            "transcript": request.text,
            "voice": {"mode": "id", "id": request.voice},
            "output_format": {
                "container": "mp3",
                "bit_rate": 128000,
                "sample_rate": 44100,
            },
            "generation_config": generation_config,
        }
        headers = {
            "X-API-Key": api_key,
            "Cartesia-Version": api_version,
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{base_url}/tts/bytes", json=payload, headers=headers)
            if resp.status_code >= 400:
                raise TTSProviderError(f"Cartesia API HTTP {resp.status_code}: {resp.text[:300]}")
            audio = resp.content

        if not audio:
            raise TTSProviderError("Cartesia returned empty audio bytes.")
        return SynthesisResult(
            audio_bytes=audio,
            audio_format="mp3",
            provider=self.META.id,
            voice=request.voice,
        )
