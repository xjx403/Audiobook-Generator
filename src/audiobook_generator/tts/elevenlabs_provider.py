"""ElevenLabs adapter (Eleven v4 / v3 / Multilingual v2 / Flash v2.5)."""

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

# Maps emotions to ElevenLabs voice_settings (stability, style)
_EMOTION_SETTINGS: dict[Emotion, tuple[float, float]] = {
    Emotion.NEUTRAL: (0.55, 0.10),
    Emotion.HAPPY: (0.45, 0.45),
    Emotion.EXCITED: (0.35, 0.65),
    Emotion.SAD: (0.60, 0.35),
    Emotion.ANGRY: (0.32, 0.70),
    Emotion.FEARFUL: (0.38, 0.55),
    Emotion.SURPRISED: (0.35, 0.60),
    Emotion.WHISPER: (0.72, 0.25),
    Emotion.TENDER: (0.65, 0.30),
    Emotion.SERIOUS: (0.68, 0.20),
    Emotion.SARCASTIC: (0.42, 0.55),
}


class ElevenLabsTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="elevenlabs",
        name="ElevenLabs (Eleven v4 / v3)",
        category="commercial_global",
        tier="S+",
        default_model="eleven_multilingual_v2",
        recommended_models=["eleven_v4", "eleven_v3", "eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5"],
        pricing_summary="约 $99~$220 / 100万字符（Flash v2.5 半价，有免费 10k 字符/月）",
        zh_quality="4.6/5 多语种表现优秀，偏国际化腔调",
        en_quality="5.0/5 英文与欧语有声书绝对天花板",
        supports_emotion=True,
        supports_cloning=True,
        supports_multi_dialect=False,
        max_chars_per_request=2500,
        requires_api_key=True,
        env_vars=["ELEVENLABS_API_KEY", "ELEVENLABS_BASE_URL"],
        default_base_url="https://api.elevenlabs.io",
        docs_url="https://elevenlabs.io/docs/api-reference/text-to-speech/convert",
        best_for="英文/出海有声书、YouTube/Audible 高端商业配音、高保真声音克隆",
        notes="英文戏剧张力全球顶尖；若面向纯中文网文，性价比推荐 MiniMax / Fish Audio / 豆包语音。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="JBFqnCBsd6RMkjVDRZzb", name="George (Warm British Storyteller)", gender="male", language="en-GB", role_hint="narrator", description="Warm narrative storytelling voice"),
            VoiceInfo(id="21m00Tcm4TlvDq8ikWAM", name="Rachel (Calm Narrative Female)", gender="female", language="en-US", role_hint="narrator", description="Calm, clear audiobook narrator"),
            VoiceInfo(id="pNInz6obpgDQGcFmaJgB", name="Adam (Deep Authoritative Male)", gender="male", language="en-US", role_hint="mature_male", description="Deep voice for dramatic roles"),
            VoiceInfo(id="EXAVITQu4vr4xnSDxMaL", name="Bella (Expressive Young Female)", gender="female", language="en-US", role_hint="young_female", description="Soft expressive female character"),
            VoiceInfo(id="TxGEqnHWrfWFTfGW9XjX", name="Josh (Energetic Young Male)", gender="male", language="en-US", role_hint="young_male", description="Dynamic male protagonist"),
            VoiceInfo(id="onwK4e9ZLuTAKqWW03F9", name="Daniel (British Authoritative)", gender="male", language="en-GB", role_hint="elder", description="Mature senior character voice"),
            VoiceInfo(id="XB0fDUnXU5powFXDhCwa", name="Charlotte (Sultry Mature Female)", gender="female", language="en-US", role_hint="mature_female", description="Mature dramatic female character"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        api_key = self._require_key("ELEVENLABS_API_KEY")
        base_url = (self.config.base_url or os.getenv("ELEVENLABS_BASE_URL") or self.META.default_base_url).rstrip("/")
        model = request.model or self.config.model or self.META.default_model
        stability, style = _EMOTION_SETTINGS.get(request.emotion, (0.55, 0.10))

        url = f"{base_url}/v1/text-to-speech/{request.voice}"
        payload = {
            "text": request.text,
            "model_id": model,
            "voice_settings": {
                "stability": stability,
                "similarity_boost": 0.78,
                "style": style,
                "use_speaker_boost": True,
                "speed": max(0.7, min(1.2, request.speed)),
            },
        }
        headers = {
            "xi-api-key": api_key,
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(url, json=payload, headers=headers, params={"output_format": "mp3_44100_128"})
            if resp.status_code >= 400:
                raise TTSProviderError(f"ElevenLabs API HTTP {resp.status_code}: {resp.text[:300]}")
            audio = resp.content

        if not audio:
            raise TTSProviderError("ElevenLabs returned empty audio.")
        return SynthesisResult(
            audio_bytes=audio,
            audio_format="mp3",
            provider=self.META.id,
            voice=request.voice,
        )
