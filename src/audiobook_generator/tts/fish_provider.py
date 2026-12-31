"""Fish Audio adapter (S3 Pro / Drama 3 / S2.1 Pro, paid & free tiers, voice cloning)."""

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

# Fish Audio inline emotion/stage direction tags supported by S3 Pro / Drama 3
_EMOTION_TAG: dict[Emotion, str] = {
    Emotion.NEUTRAL: "",
    Emotion.HAPPY: "(happy) ",
    Emotion.EXCITED: "(excited) ",
    Emotion.SAD: "(sad) ",
    Emotion.ANGRY: "(angry) ",
    Emotion.FEARFUL: "(nervous) ",
    Emotion.SURPRISED: "(surprised) ",
    Emotion.WHISPER: "(whispering) ",
    Emotion.TENDER: "(soft tone) ",
    Emotion.SERIOUS: "(serious) ",
    Emotion.SARCASTIC: "(sarcastic) ",
}


class FishAudioTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="fish_audio",
        name="Fish Audio (S3 Pro / Drama 3)",
        category="commercial_global",
        tier="S+",
        default_model="s3-pro",
        recommended_models=["s3-pro", "drama-3", "s3-pro-free", "s2.1-pro-free", "s2-pro"],
        pricing_summary="$15 / 100万 UTF-8 字节（提供 s3-pro-free / s2.1-pro-free 免费体验模型！）",
        zh_quality="5.0/5 发音准确率 95.8% 顶级自然度",
        en_quality="4.9/5 68+ 语种极高自然度",
        supports_emotion=True,
        supports_cloning=True,
        supports_multi_dialect=True,
        max_chars_per_request=2000,
        requires_api_key=True,
        env_vars=["FISH_AUDIO_API_KEY", "FISH_AUDIO_BASE_URL"],
        default_base_url="https://api.fish.audio",
        docs_url="https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech",
        best_for="性价比之王！多角色有声剧（Drama 3）、社区 200 万+ 音色库、极简零样本声音克隆",
        notes="支持直接传入 Fish Audio 社区的任意 reference_id，也支持开源权重自部署（S2-Pro / Drama 3）。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="default", name="默认自动音色 (或填写社区 reference_id)", gender="neutral", language="zh-CN", role_hint="narrator", description="留空或填 Fish Audio 音色 reference_id"),
            VoiceInfo(id="7f92f8afb8ec43bf81429cc1c9199cb1", name="沉稳男声解说 (社区热门)", gender="male", language="zh-CN", role_hint="narrator", description="适合有声书旁白与科普解说"),
            VoiceInfo(id="54a5170264694bfc8e9ad98df7bd89c3", name="温柔女声朗读 (社区热门)", gender="female", language="zh-CN", role_hint="young_female", description="温柔细腻女声"),
            VoiceInfo(id="e4642e5edccd4d9ab61a69e82d4f8a14", name="故事男青年 (社区热门)", gender="male", language="zh-CN", role_hint="young_male", description="青年男性对话角色"),
            VoiceInfo(id="802e3bc2b27e49c2995d23ef70e6ac89", name="English Storyteller Male", gender="male", language="en-US", role_hint="mature_male", description="Warm English audiobook voice"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        api_key = self._require_key("FISH_AUDIO_API_KEY")
        base_url = (self.config.base_url or os.getenv("FISH_AUDIO_BASE_URL") or self.META.default_base_url).rstrip("/")
        model = request.model or self.config.model or self.META.default_model

        prefix = _EMOTION_TAG.get(request.emotion, "")
        text = f"{prefix}{request.text}" if prefix and not request.text.startswith("(") else request.text

        payload: dict[str, object] = {
            "text": text,
            "format": "mp3",
            "mp3_bitrate": 128,
            "latency": "normal",
            "prosody": {
                "speed": max(0.5, min(2.0, request.speed)),
                "volume": int(round((request.volume - 1.0) * 10)),
            },
        }
        if request.voice and request.voice != "default":
            payload["reference_id"] = request.voice

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "model": model,
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{base_url}/v1/tts", json=payload, headers=headers)
            if resp.status_code >= 400:
                raise TTSProviderError(f"Fish Audio API HTTP {resp.status_code}: {resp.text[:300]}")
            audio = resp.content

        if not audio:
            raise TTSProviderError("Fish Audio returned empty audio bytes.")
        return SynthesisResult(
            audio_bytes=audio,
            audio_format="mp3",
            provider=self.META.id,
            voice=request.voice,
        )
